#!/usr/bin/env python3
"""Deterministic VCS/UVM regression signature clusterer with anti-fake-pass auditing.

Scans a regression root directory, a .simmer/results.json file, or an explicit
list of run directories, delegates per-log extraction and anti-fake-pass checks
to `skills/dv-triage-debug/scripts/parse_vcs_log.py`, clusters failing runs by
normalized first-error signature, isolates `SUSPECT_PASS` runs, detects
seed-dependent/flaky DV testcases, picks lightweight + FSDB-backed
representatives, and optionally diffs against a previous triage baseline JSON.

Pure Python 3 standard library only.
"""

from __future__ import annotations

import argparse
from collections import defaultdict
try:
    import fcntl
except ImportError:  # pragma: no cover
    fcntl = None  # type: ignore[assignment]
import importlib.util
import json
from pathlib import Path
import re
import sys
from typing import Any

PLUGIN_ROOT = Path(__file__).resolve().parents[3]
PARSER_PATH = PLUGIN_ROOT / "skills" / "dv-triage-debug" / "scripts" / "parse_vcs_log.py"

_spec = importlib.util.spec_from_file_location("parse_vcs_log", PARSER_PATH)
if _spec is None or _spec.loader is None:
    raise RuntimeError(f"Cannot load parse_vcs_log from {PARSER_PATH}")
_parser_mod = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_parser_mod)
parse_log = _parser_mod.parse_log

PRIMARY_LOG_NAMES = ("stdout.log", "sim.log", "run.log", "test.log")
SKIP_DIR_SUBSTRINGS = ("__VCS_VCOMP", "__MERGED_COV", "__CC_MERGED_COV", "_cov_report")
SKIP_DIR_NAMES = {"regression_results", "extra_vcs", "tmp"}
HEX_RE = re.compile(r"0x[0-9a-fA-F]+")
NUM_RE = re.compile(r"\b\d+\b")
RUN_DIR_SEED_RE = re.compile(r"__(\d+)(?:__run_p\d+)?$")


def _truncate(text: str, limit: int = 160) -> str:
    text = " ".join(text.strip().split())
    if len(text) <= limit:
        return text
    return text[: limit - 3] + "..."


def _normalize_cluster_key(parsed: dict[str, Any]) -> tuple[str, str]:
    """Return (stage, normalized_signature) for grouping failing runs."""
    stage = parsed.get("stage") or "unknown"
    fe = parsed.get("first_error")
    if isinstance(fe, dict):
        kind = fe.get("kind") or "ERR"
        src = fe.get("source") or fe.get("hierarchy") or fe.get("id") or "unknown"
        msg = fe.get("message") or ""
        norm_msg = NUM_RE.sub("<N>", HEX_RE.sub("<HEX>", msg))
        return stage, f"{stage}|{kind}|{src}|{_truncate(norm_msg, 110)}"

    sib_err = (parsed.get("metadata") or {}).get("sibling_first_error")
    if sib_err:
        norm_msg = NUM_RE.sub("<N>", HEX_RE.sub("<HEX>", str(sib_err)))
        return stage, f"{stage}|SIBLING_ERR|{_truncate(norm_msg, 120)}"

    verdict = parsed.get("verdict") or "UNKNOWN"
    return stage, f"{stage}|{verdict}|no_explicit_error_signature"


def _find_primary_log(run_dir: Path) -> Path | None:
    for name in PRIMARY_LOG_NAMES:
        cand = run_dir / name
        if cand.is_file():
            return cand
    logs = sorted(
        p
        for p in run_dir.glob("*.log")
        if p.is_file() and p.name not in ("heartbeat.log", "novas_dump.log", "tr_db.log", "stderr.log")
    )
    return logs[0] if logs else None


def _is_flock_held(lock_path: Path) -> bool:
    """Return True if another process currently holds an exclusive flock on lock_path."""
    if fcntl is None:
        return False
    try:
        with lock_path.open("rb") as fh:
            try:
                fcntl.flock(fh.fileno(), fcntl.LOCK_SH | fcntl.LOCK_NB)
            except BlockingIOError:
                return True
            else:
                fcntl.flock(fh.fileno(), fcntl.LOCK_UN)
                return False
    except OSError:
        return False


def _is_run_active(run_dir: Path, log_path: Path | None) -> bool:
    """Determine if a run is actively executing."""
    if log_path is not None:
        if Path(str(log_path) + ".pass").is_file() or Path(str(log_path) + ".err").is_file():
            return False

    lock_candidates = []
    sibling_lock = run_dir.parent / (run_dir.name + ".run.lock")
    if sibling_lock.is_file():
        lock_candidates.append(sibling_lock)
    lock_candidates.extend(p for p in run_dir.glob("*.run.lock") if p.is_file())

    for lock_p in lock_candidates:
        if _is_flock_held(lock_p):
            return True
    return bool(lock_candidates) and log_path is None


def _fsdb_bytes(run_dir: Path, parsed: dict[str, Any]) -> tuple[str | None, int]:
    meta = parsed.get("metadata") or {}
    for cand in meta.get("fsdb_files") or []:
        p = Path(cand)
        if p.is_file():
            try:
                return str(p), p.stat().st_size
            except OSError:
                return str(p), 0
    default_fsdb = run_dir / "waves.fsdb"
    if default_fsdb.is_file():
        try:
            return str(default_fsdb), default_fsdb.stat().st_size
        except OSError:
            return str(default_fsdb), 0
    return None, 0


def _discover_from_root(root: Path, max_runs: int) -> list[Path]:
    runs: list[Path] = []
    if not root.is_dir():
        return runs
    for entry in sorted(root.iterdir(), key=lambda p: p.name):
        if not entry.is_dir():
            continue
        if entry.name in SKIP_DIR_NAMES or any(tok in entry.name for tok in SKIP_DIR_SUBSTRINGS):
            continue
        if entry.name.startswith("."):
            continue
        log_p = _find_primary_log(entry)
        if log_p is not None or _is_run_active(entry, log_p):
            runs.append(entry)
            if max_runs > 0 and len(runs) >= max_runs:
                break
    return runs


def _discover_from_results_json(results_path: Path, max_runs: int) -> tuple[list[Path], dict[str, Any]]:
    data = json.loads(results_path.read_text(encoding="utf-8"))
    last_run = data.get("last_run") if isinstance(data, dict) else None
    if not isinstance(last_run, dict):
        return [], {}
    meta = {
        "run_id": last_run.get("run_id"),
        "status": last_run.get("status"),
        "command": last_run.get("command"),
        "regression_dir": last_run.get("regression_dir"),
    }
    runs: list[Path] = []
    seen: set[str] = set()
    for test in last_run.get("tests") or []:
        if not isinstance(test, dict):
            continue
        rdir = test.get("result_dir")
        if not rdir:
            log = test.get("stdout_log")
            if log:
                rdir = str(Path(log).parent)
        if rdir and rdir not in seen:
            seen.add(rdir)
            runs.append(Path(rdir))
            if max_runs > 0 and len(runs) >= max_runs:
                break
    return runs, meta


def _load_known_signatures(path: str | None) -> list[dict[str, str]]:
    if not path:
        return []
    raw = json.loads(Path(path).read_text(encoding="utf-8"))
    items: list[dict[str, str]] = []
    if isinstance(raw, list):
        for entry in raw:
            if isinstance(entry, str):
                items.append({"pattern": entry, "label": entry})
            elif isinstance(entry, dict) and entry.get("pattern"):
                items.append({
                    "pattern": str(entry["pattern"]),
                    "label": str(entry.get("label") or entry.get("id") or entry["pattern"]),
                })
    elif isinstance(raw, dict):
        for label, pat in raw.items():
            if isinstance(pat, str):
                items.append({"pattern": pat, "label": str(label)})
    return items


def _match_known(stage: str, signature: str, raw_msg: str, known: list[dict[str, str]]) -> tuple[str, str | None]:
    if stage == "env_license":
        return "Infra", "env/license/LSF"
    for item in known:
        pat = item["pattern"]
        try:
            if re.search(pat, signature, re.I) or re.search(pat, raw_msg, re.I):
                return "Known", item["label"]
        except re.error:
            if pat.lower() in signature.lower() or pat.lower() in raw_msg.lower():
                return "Known", item["label"]
    return "New", None


def _format_rep(best: dict[str, Any]) -> dict[str, Any]:
    return {
        "run_name": best["run_name"],
        "run_dir": best["run_dir"],
        "log_path": best["log_path"],
        "selector": best["selector"],
        "sequence": best["sequence"],
        "seed": best["seed"],
        "log_bytes": best["log_bytes"],
        "fsdb_path": best["fsdb_path"],
        "fsdb_bytes": best["fsdb_bytes"],
        "daidir_paths": best.get("daidir_paths") or [],
    }


def _pick_representative(members: list[dict[str, Any]]) -> dict[str, Any]:
    """Select the lightest failing run by log size."""
    def sort_key(m: dict[str, Any]) -> tuple[int, int, str]:
        return (
            int(m.get("log_bytes") or 0),
            int(m.get("fsdb_bytes") or 0),
            str(m.get("run_name") or ""),
        )

    return _format_rep(min(members, key=sort_key))


def _pick_fsdb_representative(members: list[dict[str, Any]]) -> dict[str, Any] | None:
    """Select the lightest failing run that has an actual FSDB waveform file."""
    with_fsdb = [m for m in members if m.get("fsdb_path")]
    if not with_fsdb:
        return None
    best = min(
        with_fsdb,
        key=lambda m: (int(m.get("fsdb_bytes") or 0), int(m.get("log_bytes") or 0), str(m.get("run_name") or "")),
    )
    return _format_rep(best)


def _derive_test_key(run_dir: Path, meta: dict[str, Any]) -> str:
    sel = meta.get("rerun_selector") or meta.get("uvm_testname")
    if sel:
        return str(sel)
    return RUN_DIR_SEED_RE.sub("", run_dir.name)


def _compute_baseline_diff(current: dict[str, Any], baseline_path: Path) -> dict[str, Any]:
    base = json.loads(baseline_path.read_text(encoding="utf-8"))
    base_summary = base.get("summary") or {}
    base_total = int(base_summary.get("total") or 0)
    base_passed = int(base_summary.get("passed") or 0)
    base_rate = round((base_passed / base_total) * 100.0, 2) if base_total else 0.0
    cur_rate = float(current["summary"]["pass_rate_pct"])

    base_by_sig = {c["signature"]: int(c.get("count") or 0) for c in (base.get("clusters") or []) if c.get("signature")}
    cur_by_sig = {c["signature"]: int(c.get("count") or 0) for c in (current.get("clusters") or []) if c.get("signature")}

    new_buckets = [
        {"signature": sig, "count": cnt}
        for sig, cnt in cur_by_sig.items()
        if sig not in base_by_sig
    ]
    resolved_buckets = [
        {"signature": sig, "baseline_count": cnt}
        for sig, cnt in base_by_sig.items()
        if sig not in cur_by_sig
    ]
    persistent_buckets = [
        {
            "signature": sig,
            "baseline_count": base_by_sig[sig],
            "current_count": cnt,
            "delta": cnt - base_by_sig[sig],
        }
        for sig, cnt in cur_by_sig.items()
        if sig in base_by_sig
    ]
    return {
        "baseline_file": str(baseline_path),
        "baseline_pass_rate_pct": base_rate,
        "current_pass_rate_pct": cur_rate,
        "pass_rate_delta_pct": round(cur_rate - base_rate, 2),
        "new_bucket_count": len(new_buckets),
        "resolved_bucket_count": len(resolved_buckets),
        "persistent_bucket_count": len(persistent_buckets),
        "new_buckets": new_buckets[:20],
        "resolved_buckets": resolved_buckets[:20],
        "persistent_buckets": persistent_buckets[:20],
    }


def cluster_runs(
    run_dirs: list[Path],
    known_patterns: list[dict[str, str]] | None = None,
    max_members_per_cluster: int = 10,
    source_info: dict[str, Any] | None = None,
    fast_trust_pass: bool = False,
    baseline_path: Path | None = None,
) -> dict[str, Any]:
    known = known_patterns or []
    counts = {
        "total": 0,
        "passed": 0,
        "suspect_passed": 0,
        "failed": 0,
        "running": 0,
        "incomplete": 0,
    }
    running_list: list[str] = []
    incomplete_list: list[dict[str, Any]] = []
    suspect_passes: list[dict[str, Any]] = []
    buckets: dict[tuple[str, str], list[dict[str, Any]]] = defaultdict(list)
    test_outcomes: dict[str, dict[str, list[str]]] = defaultdict(
        lambda: {"passed": [], "failed": [], "suspect": []}
    )

    for run_dir in run_dirs:
        counts["total"] += 1
        log_path = _find_primary_log(run_dir)
        if _is_run_active(run_dir, log_path):
            counts["running"] += 1
            running_list.append(str(run_dir))
            continue

        if log_path is None:
            counts["incomplete"] += 1
            incomplete_list.append({"run_dir": str(run_dir), "reason": "no_primary_log"})
            continue

        pass_sib = Path(str(log_path) + ".pass")
        err_sib = Path(str(log_path) + ".err")
        if fast_trust_pass and pass_sib.is_file() and not err_sib.is_file():
            counts["passed"] += 1
            sm = RUN_DIR_SEED_RE.search(run_dir.name)
            test_outcomes[RUN_DIR_SEED_RE.sub("", run_dir.name)]["passed"].append(
                sm.group(1) if sm else run_dir.name
            )
            continue

        parsed = parse_log(str(log_path), max_context=1, max_signatures=3)
        verdict = parsed.get("verdict")
        meta = parsed.get("metadata") or {}
        seed = meta.get("seed")
        if not seed:
            sm = RUN_DIR_SEED_RE.search(run_dir.name)
            seed = sm.group(1) if sm else None
        test_key = _derive_test_key(run_dir, meta)
        seed_label = str(seed or run_dir.name)

        if verdict == "PASS":
            counts["passed"] += 1
            test_outcomes[test_key]["passed"].append(seed_label)
            continue

        if verdict == "SUSPECT_PASS":
            counts["suspect_passed"] += 1
            test_outcomes[test_key]["suspect"].append(seed_label)
            fsdb_path, _ = _fsdb_bytes(run_dir, parsed)
            suspect_passes.append({
                "run_name": run_dir.name,
                "run_dir": str(run_dir),
                "log_path": str(log_path),
                "selector": meta.get("rerun_selector") or meta.get("uvm_testname"),
                "seed": seed,
                "fsdb_path": fsdb_path,
                "fake_pass_flags": parsed.get("fake_pass_flags") or [],
                "recommended_specialists": parsed.get("recommended_specialists") or ["wave-inspector"],
            })
            continue

        if verdict == "INCOMPLETE_OR_UNKNOWN":
            counts["incomplete"] += 1
            incomplete_list.append({
                "run_dir": str(run_dir),
                "log_path": str(log_path),
                "reason": "no_finish_or_error_marker",
            })
            continue

        counts["failed"] += 1
        test_outcomes[test_key]["failed"].append(seed_label)
        stage, sig = _normalize_cluster_key(parsed)
        fe = parsed.get("first_error") or {}
        fsdb_path, fsdb_sz = _fsdb_bytes(run_dir, parsed)

        buckets[(stage, sig)].append({
            "run_name": run_dir.name,
            "run_dir": str(run_dir),
            "log_path": str(log_path),
            "log_bytes": parsed.get("size_bytes", 0),
            "fsdb_path": fsdb_path,
            "fsdb_bytes": fsdb_sz,
            "daidir_paths": meta.get("daidir_paths") or [],
            "selector": meta.get("rerun_selector") or meta.get("uvm_testname"),
            "sequence": meta.get("uvmf_sequence"),
            "seed": seed,
            "specialists": parsed.get("recommended_specialists") or [],
            "first_error": {
                "line": fe.get("line"),
                "time": fe.get("time"),
                "source": fe.get("source"),
                "hierarchy": fe.get("hierarchy"),
                "message": fe.get("message") or meta.get("sibling_first_error"),
            },
        })

    stage_rank = {
        "env_license": 0,
        "compile": 1,
        "elab": 2,
        "runtime_uvm": 3,
        "runtime_sva": 3,
        "timeout": 4,
        "unknown": 5,
    }
    sorted_buckets = sorted(
        buckets.items(),
        key=lambda kv: (-len(kv[1]), stage_rank.get(kv[0][0], 9), kv[0][1]),
    )

    clusters: list[dict[str, Any]] = []
    for idx, ((stage, sig), members) in enumerate(sorted_buckets, 1):
        rep = _pick_representative(members)
        fsdb_rep = _pick_fsdb_representative(members)
        sample_msg = str((members[0].get("first_error") or {}).get("message") or "")
        status, known_ref = _match_known(stage, sig, sample_msg, known)
        spec_set = sorted({sp for m in members for sp in (m.get("specialists") or [])})
        clusters.append({
            "bucket_id": f"B{idx}",
            "count": len(members),
            "stage": stage,
            "classification": status,
            "known_ref": known_ref,
            "signature": sig,
            "recommended_specialists": spec_set,
            "sample_first_error": members[0]["first_error"],
            "representative": rep,
            "fsdb_representative": fsdb_rep,
            "runs": [m["run_name"] for m in members[:max_members_per_cluster]],
            "truncated_runs": max(0, len(members) - max_members_per_cluster),
        })

    # Detect seed-dependent / flaky DV testcases (same test passes on some seeds and fails/suspect on others)
    flaky_tests: list[dict[str, Any]] = []
    for tkey in sorted(test_outcomes):
        oc = test_outcomes[tkey]
        if oc["passed"] and (oc["failed"] or oc["suspect"]):
            flaky_tests.append({
                "test": tkey,
                "passed_count": len(oc["passed"]),
                "failed_count": len(oc["failed"]),
                "suspect_count": len(oc["suspect"]),
                "passed_seeds": oc["passed"][:10],
                "failed_seeds": oc["failed"][:10],
                "suspect_seeds": oc["suspect"][:10],
            })

    pass_rate = round((counts["passed"] / counts["total"]) * 100.0, 2) if counts["total"] else 0.0
    report: dict[str, Any] = {
        "source": source_info or {},
        "summary": {
            **counts,
            "pass_rate_pct": pass_rate,
            "unique_failure_buckets": len(clusters),
            "flaky_test_count": len(flaky_tests),
        },
        "clusters": clusters,
        "suspect_passes": suspect_passes[:30],
        "flaky_tests": flaky_tests[:30],
        "running": running_list[:20],
        "incomplete": incomplete_list[:20],
    }
    if baseline_path is not None:
        report["baseline_diff"] = _compute_baseline_diff(report, baseline_path)
    return report


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(
        description="Cluster VCS/UVM regression failures by normalized first-error signature with anti-fake-pass auditing."
    )
    src = parser.add_mutually_exclusive_group(required=True)
    src.add_argument("--root", help="Regression root directory containing per-test run subdirectories")
    src.add_argument("--results-json", help="Path to simmer .simmer/results.json")
    src.add_argument("--runs", nargs="+", help="Explicit list of run directories to triage")
    parser.add_argument("--known-file", help="Optional JSON file of known failure regex patterns")
    parser.add_argument("--baseline", help="Optional previous cluster_regression.py JSON report for nightly delta diff")
    parser.add_argument(
        "--fast-trust-pass",
        action="store_true",
        help="Skip log parsing for runs with sibling .pass (faster for huge archives, disables anti-fake-pass check on .pass runs)",
    )
    parser.add_argument(
        "--strict",
        action="store_true",
        help="Exit 1 if any failed, suspect_passed, or incomplete runs exist",
    )
    parser.add_argument("--max-runs", type=int, default=0, help="Cap scanned run directories (0 = unlimited)")
    parser.add_argument("--max-members", type=int, default=10, help="Max run names listed per cluster")
    parser.add_argument("--compact", action="store_true", help="Emit single-line compact JSON")
    args = parser.parse_args(argv)

    source_info: dict[str, Any] = {}
    if args.root:
        root_p = Path(args.root).resolve()
        if not root_p.is_dir():
            print(json.dumps({"error": f"regression root not found: {root_p}"}))
            return 2
        run_dirs = _discover_from_root(root_p, args.max_runs)
        source_info = {"mode": "root", "root": str(root_p)}
    elif args.results_json:
        res_p = Path(args.results_json).resolve()
        if not res_p.is_file():
            print(json.dumps({"error": f"results.json not found: {res_p}"}))
            return 2
        run_dirs, rmeta = _discover_from_results_json(res_p, args.max_runs)
        source_info = {"mode": "results_json", "results_json": str(res_p), **rmeta}
    else:
        run_dirs = [Path(p).resolve() for p in args.runs]
        source_info = {"mode": "explicit_runs", "count": len(run_dirs)}

    baseline_p = Path(args.baseline) if args.baseline else None
    if baseline_p is not None and not baseline_p.is_file():
        print(json.dumps({"error": f"baseline report not found: {baseline_p}"}))
        return 2

    known = _load_known_signatures(args.known_file)
    report = cluster_runs(
        run_dirs,
        known_patterns=known,
        max_members_per_cluster=args.max_members,
        source_info=source_info,
        fast_trust_pass=args.fast_trust_pass,
        baseline_path=baseline_p,
    )
    if args.compact:
        print(json.dumps(report, ensure_ascii=False))
    else:
        print(json.dumps(report, indent=2, ensure_ascii=False))

    if args.strict:
        s = report["summary"]
        if s["failed"] > 0 or s["suspect_passed"] > 0 or s["incomplete"] > 0:
            return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

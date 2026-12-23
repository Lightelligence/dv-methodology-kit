#!/usr/bin/env python3
"""Deterministic VCS/UVM regression signature clusterer.

Scans a regression root directory, a .simmer/results.json file, or an explicit
list of run directories, delegates per-log first-error extraction to
`skills/dv-triage-debug/scripts/parse_vcs_log.py`, and clusters failing runs by
normalized first-error signature into compact JSON.

Pure Python 3 standard library only (RHEL 7/8 compatible).
"""

from __future__ import annotations

import argparse
from collections import defaultdict
import fcntl
import importlib.util
import json
import os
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
SKIP_DIR_SUBSTRINGS = ("__VCS_VCOMP", "__XRUN_VCOMP", "__MERGED_COV", "__CC_MERGED_COV", "_cov_report")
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
    logs = sorted(p for p in run_dir.glob("*.log") if p.is_file() and p.name not in ("heartbeat.log", "novas_dump.log", "tr_db.log", "stderr.log"))
    return logs[0] if logs else None


def _is_flock_held(lock_path: Path) -> bool:
    """Return True if another process currently holds an exclusive flock on lock_path."""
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
    """Determine if a run is actively executing.

    Note: simmer retains 0-byte `<run>.run.lock` files after completion and uses
    advisory flock for liveness. A run with sibling `.pass`/`.err` is completed;
    otherwise check whether an exclusive flock is actively held (or lock file has
    no primary log yet).
    """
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
    # Lock file present and no primary log yet -> queued/starting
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


def _pick_representative(members: list[dict[str, Any]]) -> dict[str, Any]:
    """Select the lightest failing run as representative reproducer.

    Prefers runs with smallest log size; among runs with FSDB, prefers smaller FSDB
    for fast xverif turnaround.
    """
    def sort_key(m: dict[str, Any]) -> tuple[int, int, str]:
        return (
            int(m.get("log_bytes") or 0),
            int(m.get("fsdb_bytes") or 0),
            str(m.get("run_name") or ""),
        )

    best = min(members, key=sort_key)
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
    }


def cluster_runs(
    run_dirs: list[Path],
    known_patterns: list[dict[str, str]] | None = None,
    max_members_per_cluster: int = 10,
    source_info: dict[str, Any] | None = None,
) -> dict[str, Any]:
    known = known_patterns or []
    counts = {"total": 0, "passed": 0, "failed": 0, "running": 0, "incomplete": 0}
    running_list: list[str] = []
    incomplete_list: list[dict[str, Any]] = []
    buckets: dict[tuple[str, str], list[dict[str, Any]]] = defaultdict(list)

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

        # Fast-path clean sibling .pass without scanning huge passing logs unless no .pass exists
        pass_sib = Path(str(log_path) + ".pass")
        err_sib = Path(str(log_path) + ".err")
        if pass_sib.is_file() and not err_sib.is_file():
            counts["passed"] += 1
            continue

        parsed = parse_log(str(log_path), max_context=1, max_signatures=3)
        verdict = parsed.get("verdict")
        if verdict == "PASS":
            counts["passed"] += 1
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
        stage, sig = _normalize_cluster_key(parsed)
        meta = parsed.get("metadata") or {}
        fe = parsed.get("first_error") or {}
        seed = meta.get("seed")
        if not seed:
            sm = RUN_DIR_SEED_RE.search(run_dir.name)
            seed = sm.group(1) if sm else None
        fsdb_path, fsdb_sz = _fsdb_bytes(run_dir, parsed)

        buckets[(stage, sig)].append({
            "run_name": run_dir.name,
            "run_dir": str(run_dir),
            "log_path": str(log_path),
            "log_bytes": parsed.get("size_bytes", 0),
            "fsdb_path": fsdb_path,
            "fsdb_bytes": fsdb_sz,
            "selector": meta.get("rerun_selector") or meta.get("uvm_testname"),
            "sequence": meta.get("uvmf_sequence"),
            "seed": seed,
            "first_error": {
                "line": fe.get("line"),
                "time": fe.get("time"),
                "source": fe.get("source"),
                "hierarchy": fe.get("hierarchy"),
                "message": fe.get("message") or meta.get("sibling_first_error"),
            },
        })

    # Order clusters: env_license/compile/elab first or by descending count
    stage_rank = {"env_license": 0, "compile": 1, "elab": 2, "runtime_uvm": 3, "runtime_sva": 3, "timeout": 4, "unknown": 5}
    sorted_buckets = sorted(
        buckets.items(),
        key=lambda kv: (-len(kv[1]), stage_rank.get(kv[0][0], 9), kv[0][1]),
    )

    clusters: list[dict[str, Any]] = []
    for idx, ((stage, sig), members) in enumerate(sorted_buckets, 1):
        rep = _pick_representative(members)
        sample_msg = str((members[0].get("first_error") or {}).get("message") or "")
        status, known_ref = _match_known(stage, sig, sample_msg, known)
        clusters.append({
            "bucket_id": f"B{idx}",
            "count": len(members),
            "stage": stage,
            "classification": status,
            "known_ref": known_ref,
            "signature": sig,
            "sample_first_error": members[0]["first_error"],
            "representative": rep,
            "runs": [m["run_name"] for m in members[:max_members_per_cluster]],
            "truncated_runs": max(0, len(members) - max_members_per_cluster),
        })

    return {
        "source": source_info or {},
        "summary": {
            **counts,
            "unique_failure_buckets": len(clusters),
        },
        "clusters": clusters,
        "running": running_list[:20],
        "incomplete": incomplete_list[:20],
    }


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description="Cluster VCS/UVM regression failures by normalized first-error signature.")
    src = parser.add_mutually_exclusive_group(required=True)
    src.add_argument("--root", help="Regression root directory containing per-test run subdirectories")
    src.add_argument("--results-json", help="Path to simmer .simmer/results.json")
    src.add_argument("--runs", nargs="+", help="Explicit list of run directories to triage")
    parser.add_argument("--known-file", help="Optional JSON file of known failure regex patterns")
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

    known = _load_known_signatures(args.known_file)
    report = cluster_runs(
        run_dirs,
        known_patterns=known,
        max_members_per_cluster=args.max_members,
        source_info=source_info,
    )
    if args.compact:
        print(json.dumps(report, ensure_ascii=False))
    else:
        print(json.dumps(report, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

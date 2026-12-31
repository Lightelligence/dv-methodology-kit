#!/usr/bin/env python3
"""Zero-license read-only RHEL/LSF EDA environment pre-flight checker.

Inspects shell environment variables, git worktree alignment (`PROJ_DIR`),
PATH tool discovery, `xverif` LSF placement variables, shared storage free space,
and `/tmp` pitfalls without invoking any licensed EDA binary.

Pure Python 3 standard library only. Read-only, zero temporary files.
"""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from typing import Any

TOOLS_TO_CHECK = ("vcs", "vlogan", "verdi", "urg", "vcf", "bsub", "bjobs", "rg", "git")


def _git_toplevel(cwd: Path) -> str | None:
    try:
        proc = subprocess.run(
            ["git", "-C", str(cwd), "rev-parse", "--show-toplevel"],
            capture_output=True,
            text=True,
            timeout=5,
            check=False,
        )
        if proc.returncode == 0 and proc.stdout.strip():
            return str(Path(proc.stdout.strip()).resolve())
    except (subprocess.SubprocessError, OSError):
        pass
    return None


def _is_local_tmp(path_str: str) -> bool:
    norm = path_str.replace("\\", "/").rstrip("/")
    return norm == "/tmp" or norm.startswith("/tmp/") or norm == "/var/tmp" or norm.startswith("/var/tmp/")


def _dir_status(val: str | None) -> dict[str, Any]:
    if not val:
        return {"value": None, "status": "unset"}
    p = Path(val)
    return {
        "value": val,
        "status": "ok" if p.exists() else "missing_path",
    }


def inspect_env(
    *,
    cwd: Path,
    profile_path: Path | None,
    check_path: str | None,
    min_free_gb: float,
    require_xverif_lsf: bool,
    env: dict[str, str] | None = None,
) -> dict[str, Any]:
    e = dict(os.environ) if env is None else env
    errors: list[str] = []
    warnings: list[str] = []

    profile: dict[str, Any] = {}
    if profile_path:
        profile = json.loads(profile_path.read_text(encoding="utf-8"))

    expected_env_script = profile.get("env_script", "env/digital_env.sh")
    expected_queue = (profile.get("lsf") or {}).get("queue", "syn")
    reg_root_env = profile.get("regression_root_env", "SIMRESULTS")
    reg_root_default = profile.get("regression_root_default", "/nfs/regression")

    # 1. Python version
    py_ok = sys.version_info >= (3, 7)
    if not py_ok:
        errors.append(f"python_too_old: {sys.version_info.major}.{sys.version_info.minor} < 3.7")

    # 2. Git worktree vs PROJ_DIR alignment
    git_top = _git_toplevel(cwd)
    proj_dir_raw = e.get("PROJ_DIR")
    proj_dir_resolved = str(Path(proj_dir_raw).resolve()) if proj_dir_raw else None
    env_script_present = bool(git_top and (Path(git_top) / expected_env_script).is_file())

    proj_dir_aligned: bool | None = None
    if git_top and proj_dir_resolved:
        proj_dir_aligned = Path(git_top) == Path(proj_dir_resolved)
        if not proj_dir_aligned:
            errors.append(
                f"proj_dir_mismatch: PROJ_DIR={proj_dir_resolved} != git_toplevel={git_top} "
                f"(re-source {expected_env_script} inside this worktree)"
            )
    elif git_top and not proj_dir_raw:
        warnings.append(f"PROJ_DIR is unset (source {expected_env_script} before running EDA flows)")

    # 3. EDA environment variables
    vcs_home = _dir_status(e.get("VCS_HOME"))
    verdi_home = _dir_status(e.get("VERDI_HOME"))
    vcf_home = _dir_status(e.get("VC_STATIC_HOME") or e.get("VCF_HOME"))
    simresults_val = e.get(reg_root_env)
    simresults = _dir_status(simresults_val)

    if vcs_home["status"] != "ok":
        warnings.append(f"VCS_HOME={vcs_home['status']} (source {expected_env_script})")
    if verdi_home["status"] != "ok":
        warnings.append(f"VERDI_HOME={verdi_home['status']}")

    # 4. xverif LSF placement environment
    xverif_backend = e.get("XVERIF_MCP_BACKEND")
    xverif_queue = e.get("XVERIF_LSF_SESSION_QUEUE")
    xverif_issues: list[str] = []
    if xverif_backend != "lsf":
        xverif_issues.append(f"XVERIF_MCP_BACKEND={xverif_backend or 'unset'} (expected 'lsf')")
    if xverif_queue != expected_queue:
        xverif_issues.append(
            f"XVERIF_LSF_SESSION_QUEUE={xverif_queue or 'unset'} (expected '{expected_queue}')"
        )
    if xverif_issues:
        msg = "xverif_lsf_not_configured: " + "; ".join(xverif_issues)
        if require_xverif_lsf:
            errors.append(msg)
        else:
            warnings.append(msg)

    # 5. LSF execution context (compute node vs login host)
    lsb_jobid = e.get("LSB_JOBID")
    on_compute_node = bool(lsb_jobid)

    # 6. PATH tools discovery
    tools_on_path = {tool: (shutil.which(tool) is not None) for tool in TOOLS_TO_CHECK}
    if not tools_on_path["bsub"] and not on_compute_node:
        warnings.append("bsub not found on PATH (verify LSF environment)")

    # 7. Storage & /tmp pitfall check
    target_storage_str = check_path or simresults_val or reg_root_default
    storage_info: dict[str, Any] = {
        "checked_path": target_storage_str,
        "is_local_tmp": _is_local_tmp(target_storage_str),
        "exists": False,
        "free_gb": None,
        "total_gb": None,
    }
    if storage_info["is_local_tmp"]:
        errors.append(
            f"local_tmp_path: {target_storage_str} is on login-host /tmp (invisible to LSF compute nodes; use shared NFS)"
        )
    target_p = Path(target_storage_str)
    if target_p.exists():
        storage_info["exists"] = True
        try:
            usage = shutil.disk_usage(target_p)
            free_gb = round(usage.free / (1024**3), 2)
            total_gb = round(usage.total / (1024**3), 2)
            storage_info["free_gb"] = free_gb
            storage_info["total_gb"] = total_gb
            if free_gb < min_free_gb:
                errors.append(
                    f"low_disk_space: {target_storage_str} has only {free_gb} GB free (< {min_free_gb} GB)"
                )
        except OSError as exc:
            warnings.append(f"disk_usage_check_failed: {exc}")
    elif check_path:
        warnings.append(f"checked storage path does not exist yet: {check_path}")

    return {
        "ok": len(errors) == 0,
        "errors": errors,
        "warnings": warnings,
        "python": {
            "version": f"{sys.version_info.major}.{sys.version_info.minor}.{sys.version_info.micro}",
            "executable": sys.executable,
            "ok": py_ok,
        },
        "worktree": {
            "cwd": str(cwd.resolve()),
            "git_toplevel": git_top,
            "proj_dir": proj_dir_raw,
            "proj_dir_aligned": proj_dir_aligned,
            "expected_env_script": expected_env_script,
            "env_script_present": env_script_present,
        },
        "eda_env": {
            "VCS_HOME": vcs_home,
            "VERDI_HOME": verdi_home,
            "VC_STATIC_HOME": vcf_home,
            reg_root_env: simresults,
        },
        "xverif_env": {
            "XVERIF_MCP_BACKEND": xverif_backend,
            "XVERIF_LSF_SESSION_QUEUE": xverif_queue,
            "expected_queue": expected_queue,
        },
        "lsf": {
            "on_compute_node": on_compute_node,
            "LSB_JOBID": lsb_jobid,
            "expected_queue": expected_queue,
            "bsub_available": tools_on_path["bsub"],
        },
        "tools_on_path": tools_on_path,
        "storage": storage_info,
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--cwd", default=".", help="Target workspace/worktree directory (default: .)")
    ap.add_argument("--profile", default=None, help="Optional project adapter profile.json")
    ap.add_argument("--check-path", default=None, help="Shared storage or output directory to check for /tmp trap & free space")
    ap.add_argument("--min-free-gb", type=float, default=5.0, help="Minimum free disk space in GB before flagging error (default: 5.0)")
    ap.add_argument("--require-xverif-lsf", action="store_true", help="Treat missing XVERIF_MCP_BACKEND=lsf / queue mismatch as strict error")
    ap.add_argument("--strict", action="store_true", help="Exit 1 if any errors are detected")
    args = ap.parse_args(argv)

    profile_p = Path(args.profile) if args.profile else None
    if profile_p and not profile_p.is_file():
        print(json.dumps({"error": f"Profile not found: {profile_p}"}), file=sys.stderr)
        return 2

    res = inspect_env(
        cwd=Path(args.cwd),
        profile_path=profile_p,
        check_path=args.check_path,
        min_free_gb=args.min_free_gb,
        require_xverif_lsf=args.require_xverif_lsf,
    )
    print(json.dumps(res, indent=2, ensure_ascii=False))
    if args.strict and not res["ok"]:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

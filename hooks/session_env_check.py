#!/usr/bin/env python3
"""Antigravity SessionStart hook for dv-methodology-kit (generic RHEL/LSF/VCS).

Checks VCS_HOME, VERDI_HOME, LSF (bsub), SIMRESULTS, and optional project
`.dv-kit/profile.json`, then injects a compact one-block environment snapshot.
Pure Python 3 stdlib only; always emits valid protojson and exits 0.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
import shutil
import sys
from typing import Any


def _short_ver(path_val: str | None) -> str:
    if not path_val:
        return "unset"
    p = Path(path_val)
    if not p.exists():
        return f"missing({path_val})"
    return p.name


def _load_project_profile(ws_root: Path) -> dict[str, Any]:
    candidates: list[Path] = []
    if os.environ.get("DV_KIT_PROFILE"):
        candidates.append(Path(os.environ["DV_KIT_PROFILE"]))
    candidates.append(ws_root / ".dv-kit" / "profile.json")
    for cand in candidates:
        if cand.is_file():
            try:
                return json.loads(cand.read_text(encoding="utf-8"))
            except Exception:
                return {}
    return {}


def main() -> int:
    try:
        raw = sys.stdin.read()
        payload = json.loads(raw) if raw.strip() else {}
    except Exception:
        payload = {}

    cwd = payload.get("cwd") or os.getcwd()
    ws_paths = payload.get("workspacePaths") or [cwd]
    ws_root = Path(ws_paths[0]) if ws_paths else Path(cwd)

    profile = _load_project_profile(ws_root)
    env_script = profile.get("env_script") or "env/digital_env.sh"
    lsf_queue = (profile.get("lsf") or {}).get("queue") or os.environ.get("DV_KIT_LSF_QUEUE") or "syn"
    reg_env = profile.get("regression_root_env") or "SIMRESULTS"
    reg_default = profile.get("regression_root_default") or "/nfs/regression"

    vcs = _short_ver(os.environ.get("VCS_HOME"))
    verdi = _short_ver(os.environ.get("VERDI_HOME"))
    bsub_ok = shutil.which("bsub") is not None
    simresults = os.environ.get(reg_env) or reg_default
    has_env_script = (ws_root / env_script).is_file()

    warnings: list[str] = []
    if vcs in ("unset",) or vcs.startswith("missing"):
        hint = f" (source {env_script} before EDA)" if has_env_script else ""
        warnings.append(f"VCS_HOME unset{hint}")
    if verdi in ("unset",) or verdi.startswith("missing"):
        warnings.append("VERDI_HOME unset")
    if not bsub_ok and not os.environ.get("LSB_JOBID"):
        warnings.append("bsub not on PATH")

    lines = [
        "[dv-methodology-kit env snapshot]",
        f"EDA: VCS={vcs} | Verdi={verdi} | bsub={'ok' if bsub_ok else 'MISSING'} | {reg_env}={simresults}",
        f"Project: profile={'loaded' if profile else 'default'} | env_script={'present' if has_env_script else 'absent'} | queue={lsf_queue}",
    ]
    if warnings:
        lines.append("Warnings: " + "; ".join(warnings))

    out = {
        "injectSteps": [
            {
                "systemMessage": {
                    "systemMessage": "\n".join(lines),
                }
            }
        ]
    }
    sys.stdout.write(json.dumps(out))
    return 0


if __name__ == "__main__":
    sys.exit(main())

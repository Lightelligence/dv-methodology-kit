#!/usr/bin/env python3
"""Antigravity SessionStart hook for dv-methodology-kit (RHEL / XinAnRiver).

Checks VCS_HOME, VERDI_HOME, XVERIF_HOME, LSF (bsub), simmer, and SIMRESULTS,
then injects a compact one-block environment snapshot into the session.
Pure Python 3 stdlib only; always emits valid protojson and exits 0.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
import shutil
import sys


def _short_ver(path_val: str | None) -> str:
    if not path_val:
        return "unset"
    p = Path(path_val)
    if not p.exists():
        return f"missing({path_val})"
    return p.name


def main() -> int:
    try:
        raw = sys.stdin.read()
        payload = json.loads(raw) if raw.strip() else {}
    except Exception:
        payload = {}

    cwd = payload.get("cwd") or os.getcwd()
    ws_paths = payload.get("workspacePaths") or [cwd]
    ws_root = Path(ws_paths[0]) if ws_paths else Path(cwd)

    vcs = _short_ver(os.environ.get("VCS_HOME"))
    verdi = _short_ver(os.environ.get("VERDI_HOME"))
    xverif = os.environ.get("XVERIF_HOME") or "/nfs/dv/shared/dv_repos/xverif"
    xverif_ok = Path(xverif).is_dir()
    bsub_ok = shutil.which("bsub") is not None
    simresults = os.environ.get("SIMRESULTS") or "/nfs/regression"
    has_digital_env = (ws_root / "env" / "digital_env.sh").is_file()
    simmer_results = ws_root / ".simmer" / "results.json"

    warnings: list[str] = []
    if vcs in ("unset",) or vcs.startswith("missing"):
        warnings.append("VCS_HOME unset (source env/digital_env.sh before EDA)")
    if verdi in ("unset",) or verdi.startswith("missing"):
        warnings.append("VERDI_HOME unset")
    if not bsub_ok:
        warnings.append("bsub not on PATH")
    if not xverif_ok:
        warnings.append(f"XVERIF_HOME missing ({xverif})")

    lines = [
        "[dv-methodology-kit env snapshot]",
        f"EDA: VCS={vcs} | Verdi={verdi} | xverif={'ok' if xverif_ok else 'MISSING'} | bsub={'ok' if bsub_ok else 'MISSING'} | SIMRESULTS={simresults}",
        f"Project: digital_env.sh={'present' if has_digital_env else 'absent'} | last_simmer_results={'present' if simmer_results.is_file() else 'none'} | queue=syn",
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

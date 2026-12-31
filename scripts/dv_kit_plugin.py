#!/usr/bin/env python3
"""Multi-client helper for dv-methodology-kit (OpenCode v2 config/install & plugin doctor).

Pure Python 3 stdlib only.
"""

from __future__ import annotations

import argparse
from datetime import datetime
import json
import os
from pathlib import Path
import shutil
import sys
from typing import Any

ROOT = Path(__file__).resolve().parent.parent


def opencode_config(root: Path = ROOT) -> dict[str, Any]:
    """Build an OpenCode v2 configuration pointing at this checkout with absolute paths."""
    resolved = root.resolve()
    instructions = [
        str(path)
        for path in (
            resolved / "rules" / "AGENTS.md",
            resolved / "rules" / "performance.md",
        )
        if path.is_file()
    ]
    return {
        "$schema": "https://opencode.ai/config.json",
        "skills": [str(resolved / "skills")],
        "instructions": instructions,
    }


def _default_opencode_config_path() -> Path:
    xdg = os.environ.get("XDG_CONFIG_HOME")
    base = Path(xdg) if xdg else (Path.home() / ".config")
    return base / "opencode" / "opencode.json"


def _merge_unique_list(existing: Any, additions: list[str]) -> list[str]:
    out: list[str] = []
    if isinstance(existing, list):
        for item in existing:
            if isinstance(item, str) and item not in out:
                out.append(item)
    for item in additions:
        if item not in out:
            out.append(item)
    return out


def install_opencode(config_path: Path, root: Path = ROOT) -> dict[str, Any]:
    """Safely merge dv-methodology-kit into an OpenCode v2 config file with .bak backup."""
    cfg_patch = opencode_config(root)
    config_path = config_path.expanduser().resolve()
    config_path.parent.mkdir(parents=True, exist_ok=True)

    backup_path: str | None = None
    merged: dict[str, Any] = {}
    if config_path.is_file():
        raw = config_path.read_text(encoding="utf-8")
        merged = json.loads(raw) if raw.strip() else {}
        if not isinstance(merged, dict):
            raise ValueError(f"Expected JSON object in {config_path}")
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        bak = config_path.with_name(f"{config_path.name}.{stamp}.bak")
        shutil.copy2(config_path, bak)
        backup_path = str(bak)

    merged.setdefault("$schema", cfg_patch["$schema"])
    merged["skills"] = _merge_unique_list(merged.get("skills"), cfg_patch["skills"])
    merged["instructions"] = _merge_unique_list(merged.get("instructions"), cfg_patch["instructions"])

    config_path.write_text(json.dumps(merged, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return {
        "ok": True,
        "config": str(config_path),
        "backup": backup_path,
        "skills": merged["skills"],
        "instructions": merged["instructions"],
    }


def doctor(root: Path = ROOT) -> dict[str, Any]:
    """Verify plugin manifests, hooks, skills, and rule files exist and parse cleanly."""
    resolved = root.resolve()
    required_json = [
        "plugin.json",
        ".antigravity-plugin/plugin.json",
        ".claude-plugin/plugin.json",
        ".agents/plugins/marketplace.json",
        ".claude-plugin/marketplace.json",
        "hooks.json",
    ]
    manifests: dict[str, str] = {}
    errors: list[str] = []
    for rel in required_json:
        path = resolved / rel
        if not path.is_file():
            errors.append(f"missing {rel}")
            continue
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            if "version" in data:
                manifests[rel] = str(data["version"])
        except Exception as exc:
            errors.append(f"invalid JSON in {rel}: {exc}")

    # Verify hook script paths referenced in hooks.json exist
    hooks_file = resolved / "hooks.json"
    if hooks_file.is_file():
        try:
            hooks_data = json.loads(hooks_file.read_text(encoding="utf-8"))
            for section in hooks_data.values():
                if not isinstance(section, dict):
                    continue
                for entries in section.values():
                    if not isinstance(entries, list):
                        continue
                    for item in entries:
                        sub_hooks = item.get("hooks", [item]) if isinstance(item, dict) else []
                        for h in sub_hooks:
                            cmd = h.get("command", "") if isinstance(h, dict) else ""
                            for tok in cmd.split():
                                if tok.startswith("./") and not (resolved / tok[2:]).is_file():
                                    errors.append(f"missing hook script referenced in hooks.json: {tok}")
        except Exception as exc:
            errors.append(f"failed inspecting hooks.json: {exc}")

    versions = set(manifests.values())
    if len(versions) > 1:
        errors.append(f"manifest version mismatch: {manifests}")

    skills = sorted(p.parent.name for p in (resolved / "skills").glob("*/SKILL.md"))
    if not skills:
        errors.append("no skills found under skills/*/SKILL.md")

    rules = sorted(p.name for p in (resolved / "rules").glob("*.md"))
    if not rules:
        errors.append("no rule files found under rules/*.md")

    return {
        "ok": not errors,
        "root": str(resolved),
        "versions": manifests,
        "skill_count": len(skills),
        "rules": rules,
        "errors": errors,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("opencode", help="print OpenCode v2 configuration JSON for this installation")
    p_inst = commands.add_parser(
        "install-opencode",
        help="safely merge this plugin into OpenCode v2 opencode.json (with .bak backup)",
    )
    p_inst.add_argument(
        "--config",
        type=Path,
        default=_default_opencode_config_path(),
        help="Target opencode.json path (default: $XDG_CONFIG_HOME/opencode/opencode.json)",
    )
    commands.add_parser("doctor", help="validate plugin manifests, hooks, skills, and rules")
    args = parser.parse_args(argv)

    if args.command == "opencode":
        print(json.dumps(opencode_config(), indent=2))
        return 0
    if args.command == "install-opencode":
        res = install_opencode(args.config)
        print(json.dumps(res, indent=2, ensure_ascii=False))
        return 0
    report = doctor()
    print(json.dumps(report, indent=2))
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())

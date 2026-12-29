#!/usr/bin/env python3
"""Multi-client helper for dv-methodology-kit (OpenCode v2 config & plugin doctor).

Pure Python 3 stdlib only. Never modifies user configuration files in place.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parent.parent


def opencode_config(root: Path = ROOT) -> dict:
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


def doctor(root: Path = ROOT) -> dict:
    """Verify plugin manifests, skills, and rule files exist and parse cleanly."""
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


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("opencode", help="print OpenCode v2 configuration for this installation")
    commands.add_parser("doctor", help="validate plugin manifests, skills, and rules")
    args = parser.parse_args()

    if args.command == "opencode":
        print(json.dumps(opencode_config(), indent=2))
    elif args.command == "doctor":
        report = doctor()
        print(json.dumps(report, indent=2))
        if not report["ok"]:
            sys.exit(1)


if __name__ == "__main__":
    main()

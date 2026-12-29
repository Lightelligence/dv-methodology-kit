#!/usr/bin/env bash
# Mount/unmount dv-methodology-kit into a XinAnRiver checkout (or another RHEL DV project).
#
# Only the kit mount and its configured skill overrides are managed here.
#   1. Symlinks <target>/.agents/plugins/dv-methodology-kit -> <this repo>
#   2. Reads overlapping_kit_skills from adapters/xinanriver/profile.json and hides
#      them in <target>/.claude/settings.local.json (skillOverrides)
#   3. Removes those overlapping symlinks from <target>/.agents/skills/
set -Eeuo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PLUGIN_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"

TARGET_REPO=""
UNINSTALL=0

usage() {
  cat <<'EOF'
Usage:
  install.sh --target <repo_dir>
  install.sh --target <repo_dir> --uninstall
EOF
}

while [[ $# -gt 0 ]]; do
  case "$1" in
    --target) TARGET_REPO="$2"; shift 2 ;;
    --uninstall) UNINSTALL=1; shift ;;
    -h|--help) usage; exit 0 ;;
    *) echo "Unknown arg: $1" >&2; usage >&2; exit 2 ;;
  esac
done

if [[ -z "${TARGET_REPO}" ]]; then
  echo "ERROR: --target <repo_dir> is required" >&2
  usage >&2
  exit 2
fi

TARGET_REPO="$(cd "${TARGET_REPO}" && pwd)"
PLUGIN_LINK="${TARGET_REPO}/.agents/plugins/dv-methodology-kit"

if [[ -e "${PLUGIN_LINK}" && ! -L "${PLUGIN_LINK}" ]]; then
  echo "ERROR: refusing to replace a non-symlink: ${PLUGIN_LINK}" >&2
  exit 1
fi

if [[ "${UNINSTALL}" == "1" ]]; then
  rm -f "${PLUGIN_LINK}"
  echo "Removed ${PLUGIN_LINK}"
  echo "Tip: run 'python3 third_party/claude_kit/bin/claude-kit attach --manifest .claude/kit-attachment.toml' to restore default kit links."
  exit 0
fi

mkdir -p "${TARGET_REPO}/.agents/plugins"

# Update .claude/settings.local.json (gitignored) & .agents/skills/ using profile.json list
mkdir -p "${TARGET_REPO}/.claude"
python3 - "${PLUGIN_ROOT}/adapters/xinanriver/profile.json" "${TARGET_REPO}/.claude/settings.local.json" "${TARGET_REPO}/.agents/skills" <<'PY'
import json, sys
from pathlib import Path

profile_path, settings_path, skills_dir = Path(sys.argv[1]), Path(sys.argv[2]), Path(sys.argv[3])
profile = json.loads(profile_path.read_text(encoding="utf-8"))
overlaps = [str(s) for s in profile.get("overlapping_kit_skills") or []]

data = {}
if settings_path.is_file():
    data = json.loads(settings_path.read_text(encoding="utf-8"))
if not isinstance(data, dict):
    sys.exit(f"Expected a JSON object in {settings_path}")
overrides = data.setdefault("skillOverrides", {})
if not isinstance(overrides, dict):
    sys.exit(f"Expected skillOverrides to be an object in {settings_path}")
for name in overlaps:
    overrides[name] = "off"
settings_path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
print(f"[ok] Updated {settings_path} skillOverrides ({len(overlaps)} skills)")

if skills_dir.is_dir():
    removed = []
    for name in overlaps:
        link = skills_dir / name
        if link.is_symlink():
            link.unlink()
            removed.append(name)
    if removed:
        print(f"[ok] Removed overlapping skill links from .agents/skills/: {', '.join(removed)}")
PY

ln -sfnT "${PLUGIN_ROOT}" "${PLUGIN_LINK}"
echo "[ok] Mounted plugin: ${PLUGIN_LINK} -> ${PLUGIN_ROOT}"

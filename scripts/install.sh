#!/usr/bin/env bash
# Mount/unmount dv-methodology-kit into a XinAnRiver checkout (or another RHEL DV project).
#
# What it does (idempotent, never modifies tracked files in target repo):
#   1. Symlinks <target>/.agents/plugins/dv-methodology-kit -> <this repo>
#   2. Reads overlapping_kit_skills from adapters/xinanriver/profile.json and hides
#      them in <target>/.claude/settings.local.json (skillOverrides)
#   3. Removes those overlapping symlinks from <target>/.agents/skills/
#   4. Optionally re-points <target>/.agents/skills/{xverif,x-npi,xsimdebug,xverif-admin,xwiki}
#      to /nfs/dv/shared/dv_repos/xverif/skills/ so older vendored copies don't shadow newer ones
set -Eeuo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PLUGIN_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"
XVERIF_SHARED_SKILLS="/nfs/dv/shared/dv_repos/xverif/skills"

TARGET_REPO=""
UNINSTALL=0
SYNC_XVERIF_SKILLS=1

usage() {
  cat <<'EOF'
Usage:
  install.sh --target <repo_dir> [--no-xverif-skill-dedup]
  install.sh --target <repo_dir> --uninstall
EOF
}

while [[ $# -gt 0 ]]; do
  case "$1" in
    --target) TARGET_REPO="$2"; shift 2 ;;
    --no-xverif-skill-dedup) SYNC_XVERIF_SKILLS=0; shift ;;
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

if [[ "${UNINSTALL}" == "1" ]]; then
  rm -rf "${PLUGIN_LINK}"
  echo "Removed ${PLUGIN_LINK}"
  echo "Tip: run 'python3 third_party/claude_kit/bin/claude-kit attach --manifest .claude/kit-attachment.toml' to restore default kit links."
  exit 0
fi

mkdir -p "${TARGET_REPO}/.agents/plugins"
rm -rf "${PLUGIN_LINK}"
ln -s "${PLUGIN_ROOT}" "${PLUGIN_LINK}"
echo "[ok] Mounted plugin: ${PLUGIN_LINK} -> ${PLUGIN_ROOT}"

# Remind about xverif MCP status relative to kit plugin
if [[ -f "${TARGET_REPO}/.agents/plugins/kit/mcp_config.json" ]] && grep -q '"xverif"' "${TARGET_REPO}/.agents/plugins/kit/mcp_config.json"; then
  echo "[info] Detected kit plugin defines 'xverif' MCP (kit_xverif); dv-methodology-kit's xverif server stays disabled by default to avoid duplicate tool schemas."
fi

# Update .claude/settings.local.json (gitignored) & .agents/skills/ using profile.json list
mkdir -p "${TARGET_REPO}/.claude"
python3 - "${PLUGIN_ROOT}/adapters/xinanriver/profile.json" "${TARGET_REPO}/.claude/settings.local.json" "${TARGET_REPO}/.agents/skills" <<'PY'
import json, os, sys
from pathlib import Path

profile_path, settings_path, skills_dir = Path(sys.argv[1]), Path(sys.argv[2]), Path(sys.argv[3])
profile = json.loads(profile_path.read_text(encoding="utf-8"))
overlaps = [str(s) for s in profile.get("overlapping_kit_skills") or []]

data = {}
if settings_path.is_file():
    try:
        data = json.loads(settings_path.read_text(encoding="utf-8"))
    except Exception:
        data = {}
if not isinstance(data, dict):
    data = {}
overrides = data.setdefault("skillOverrides", {})
if isinstance(overrides, dict):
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

# Deduplicate xverif skills in .agents/skills/
if [[ -d "${TARGET_REPO}/.agents/skills" ]]; then
  if [[ "${SYNC_XVERIF_SKILLS}" == "1" && -d "${XVERIF_SHARED_SKILLS}" ]]; then
    for name in xverif x-npi xsimdebug xverif-admin xwiki; do
      if [[ -d "${XVERIF_SHARED_SKILLS}/${name}" ]]; then
        rm -rf "${TARGET_REPO}/.agents/skills/${name}"
        ln -s "${XVERIF_SHARED_SKILLS}/${name}" "${TARGET_REPO}/.agents/skills/${name}"
      fi
    done
    echo "[ok] Pointed .agents/skills/{xverif,x-npi,xsimdebug,xverif-admin,xwiki} to ${XVERIF_SHARED_SKILLS}"
  fi
fi

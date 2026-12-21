#!/usr/bin/env bash
# Mount/unmount dv_skills_config into a XinAnRiver checkout (or another RHEL DV project).
#
# What it does (idempotent, never modifies tracked files in target repo):
#   1. Symlinks <target>/.agents/plugins/dv_skills_config -> <this repo>
#   2. Updates <target>/.claude/settings.local.json with skillOverrides hiding
#      overlapping kit skills (rtl-dv-debugging, dv-engineering, dv-test)
#   3. Removes those 3 overlapping symlinks from <target>/.agents/skills/
#   4. Optionally re-points <target>/.agents/skills/{xverif,x-npi,xsimdebug,xverif-admin,xwiki}
#      to /nfs/dv/shared/dv_repos/xverif/skills/ so older vendored copies don't shadow newer ones
#   5. Optionally installs a thin `agy-dv` wrapper into ~/.local/bin/agy-dv that sources
#      env/digital_env.sh before launching `agy` (ensuring deterministic MCP env inheritance).
set -Eeuo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PLUGIN_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"
XVERIF_SHARED_SKILLS="/nfs/dv/shared/dv_repos/xverif/skills"

TARGET_REPO=""
INSTALL_WRAPPER=0
UNINSTALL=0
SYNC_XVERIF_SKILLS=1

usage() {
  cat <<'EOF'
Usage:
  install.sh --target <repo_dir> [--install-agy-dv] [--no-xverif-skill-dedup]
  install.sh --target <repo_dir> --uninstall
EOF
}

while [[ $# -gt 0 ]]; do
  case "$1" in
    --target) TARGET_REPO="$2"; shift 2 ;;
    --install-agy-dv) INSTALL_WRAPPER=1; shift ;;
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
PLUGIN_LINK="${TARGET_REPO}/.agents/plugins/dv_skills_config"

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

# Avoid duplicate xverif MCP registration if project already has .agents/plugins/kit/mcp_config.json with xverif
if [[ -f "${TARGET_REPO}/.agents/plugins/kit/mcp_config.json" ]] && grep -q '"xverif"' "${TARGET_REPO}/.agents/plugins/kit/mcp_config.json"; then
  echo "[info] Detected kit plugin also defines 'xverif' MCP (as kit_xverif); dv_skills_config exposes 'dv_skills_config_xverif' as a standalone RHEL fallback."
fi

# Update .claude/settings.local.json (gitignored) to disable overlapping kit skills
mkdir -p "${TARGET_REPO}/.claude"
python3 - "${TARGET_REPO}/.claude/settings.local.json" <<'PY'
import json, sys
from pathlib import Path

p = Path(sys.argv[1])
data = {}
if p.is_file():
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        data = {}
if not isinstance(data, dict):
    data = {}
overrides = data.setdefault("skillOverrides", {})
if isinstance(overrides, dict):
    for name in ("rtl-dv-debugging", "dv-engineering", "dv-test"):
        overrides[name] = "off"
p.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
print(f"[ok] Updated {p} skillOverrides")
PY

# Clean overlapping symlinks in .agents/skills/
if [[ -d "${TARGET_REPO}/.agents/skills" ]]; then
  for name in rtl-dv-debugging dv-engineering dv-test; do
    if [[ -L "${TARGET_REPO}/.agents/skills/${name}" ]]; then
      rm -f "${TARGET_REPO}/.agents/skills/${name}"
      echo "[ok] Removed overlapping skill link: .agents/skills/${name}"
    fi
  done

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

if [[ "${INSTALL_WRAPPER}" == "1" ]]; then
  mkdir -p "${HOME}/.local/bin"
  cat > "${HOME}/.local/bin/agy-dv" <<'EOF'
#!/usr/bin/env bash
# Launch Antigravity CLI with XinAnRiver EDA environment preloaded so stdio MCP
# servers (xverif, soc-build-bazel, soc-lsp) inherit VCS/Verdi/XVERIF/LSF vars.
set -Eeuo pipefail
repo_root="$(git rev-parse --show-toplevel 2>/dev/null || true)"
if [[ -n "${repo_root}" && -f "${repo_root}/env/digital_env.sh" ]]; then
  export DIGITAL_ENV_SKIP_GIT_WRITES=1
  # shellcheck disable=SC1091
  source "${repo_root}/env/digital_env.sh" >/dev/null
fi
exec agy "$@"
EOF
  chmod +x "${HOME}/.local/bin/agy-dv"
  echo "[ok] Installed launcher: ${HOME}/.local/bin/agy-dv"
fi

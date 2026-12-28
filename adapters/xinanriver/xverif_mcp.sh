#!/usr/bin/env bash
# Deterministic RHEL xverif MCP launcher for dv-methodology-kit.
# Ensures XVERIF_HOME, VCS_HOME, VERDI_HOME, and LSF env are present before
# starting xverif_mcp.server (avoiding login-shell env drift in MCP subprocesses).
set -Eeuo pipefail

# Locate repo root if invoked inside a XinAnRiver checkout so we can source
# env/digital_env.sh (with DIGITAL_ENV_SKIP_GIT_WRITES=1 to avoid git lock races).
repo_root="$(git rev-parse --show-toplevel 2>/dev/null || true)"
if [[ -z "${XVERIF_HOME:-}" || -z "${VCS_HOME:-}" || -z "${VERDI_HOME:-}" ]]; then
  if [[ -n "${repo_root}" && -f "${repo_root}/env/digital_env.sh" ]]; then
    export DIGITAL_ENV_SKIP_GIT_WRITES=1
    # shellcheck disable=SC1091
    source "${repo_root}/env/digital_env.sh" >/dev/null 2>&1 || true
  fi
fi

xverif_home="${XVERIF_HOME:-/nfs/dv/shared/dv_repos/xverif}"
if [[ ! -d "${xverif_home}" ]]; then
  echo "dv-methodology-kit xverif MCP error: XVERIF_HOME not found: ${xverif_home}" >&2
  exit 2
fi

python_bin="${XVERIF_PYTHON:-}"
if [[ -z "${python_bin}" ]]; then
  if [[ -n "${CONDA_PREFIX:-}" && -x "${CONDA_PREFIX}/bin/python3" ]]; then
    python_bin="${CONDA_PREFIX}/bin/python3"
  elif [[ -x "${HOME}/.conda/envs/sun/bin/python3" ]]; then
    python_bin="${HOME}/.conda/envs/sun/bin/python3"
  else
    python_bin="$(command -v python3 || true)"
  fi
fi

if [[ -z "${python_bin}" || ! -x "${python_bin}" ]]; then
  echo "dv-methodology-kit xverif MCP error: usable python3 not found" >&2
  exit 2
fi

export XVERIF_HOME="${xverif_home}"
export XVERIF_MCP_BACKEND="${XVERIF_MCP_BACKEND:-lsf}"
export XVERIF_LSF_SESSION_QUEUE="${XVERIF_LSF_SESSION_QUEUE:-syn}"
export XVERIF_XCOV_PYTHON="${XVERIF_XCOV_PYTHON:-${python_bin}}"
export PYTHONPATH="${XVERIF_HOME}/xverif_mcp/src:${XVERIF_HOME}${PYTHONPATH:+:${PYTHONPATH}}"

exec "${python_bin}" -m xverif_mcp.server "$@"

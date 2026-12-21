#!/usr/bin/env bash
# Controlled single-case DV execution wrapper for RHEL + LSF (Option A).
# Enforces:
#   - env/digital_env.sh bootstrap (DIGITAL_ENV_SKIP_GIT_WRITES=1)
#   - bsub -q syn placement (never runs EDA directly on login host)
#   - shared VCOMP safety (forbids --dir-suffix)
#   - structured JSON receipt under out/logs/dv_single_receipts/ (shared storage)
#
# Usage:
#   run_dv_single.sh comp  [--bench sys_tb] [--dry-run]
#   run_dv_single.sh sim   --test <test_name> [--bench sys_tb] [--seed 0] [--waves] [--timeout 4] [--dry-run]
#   run_dv_single.sh lint  --module <rtl_module> [--dry-run]
#   run_dv_single.sh flist --module <rtl_module> [--dry-run]
set -Eeuo pipefail

usage() {
  cat <<'EOF'
Usage:
  run_dv_single.sh comp  [--bench sys_tb] [--mem 32G] [--slots 8] [--dry-run]
  run_dv_single.sh sim   --test <name> [--bench sys_tb] [--seed <N>] [--waves] [--timeout <H>] [--mem 16G] [--slots 4] [--dry-run]
  run_dv_single.sh lint  --module <mod> [--mem 16G] [--dry-run]
  run_dv_single.sh flist --module <mod> [--dry-run]
EOF
}

if [[ $# -lt 1 ]]; then
  usage >&2
  exit 2
fi

ACTION="$1"
shift

BENCH="sys_tb"
TEST_NAME=""
MODULE=""
SEED=""
WAVES=0
TIMEOUT_H=4
QUEUE="${LSF_QUEUE:-syn}"
SLOTS=""
MEM=""
DRY_RUN=0
UVM_MAX_QUIT=20000

while [[ $# -gt 0 ]]; do
  case "$1" in
    --bench) BENCH="$2"; shift 2 ;;
    --test) TEST_NAME="$2"; shift 2 ;;
    --module) MODULE="$2"; shift 2 ;;
    --seed) SEED="$2"; shift 2 ;;
    --waves) WAVES=1; shift ;;
    --timeout) TIMEOUT_H="$2"; shift 2 ;;
    --queue) QUEUE="$2"; shift 2 ;;
    --slots) SLOTS="$2"; shift 2 ;;
    --mem) MEM="$2"; shift 2 ;;
    --uvm-max-quit-count) UVM_MAX_QUIT="$2"; shift 2 ;;
    --dry-run) DRY_RUN=1; shift ;;
    -h|--help) usage; exit 0 ;;
    *) echo "Unknown argument: $1" >&2; usage >&2; exit 2 ;;
  esac
done

# Reject wildcard/multi-test selectors to keep this wrapper strictly single-case.
if [[ "${TEST_NAME}" == *"*"* || "${TEST_NAME}" == *","* || "${TEST_NAME}" == *" "* ]]; then
  echo "ERROR: run_dv_single.sh is single-case only; wildcards/lists are not allowed in --test: ${TEST_NAME}" >&2
  exit 2
fi

if [[ "${QUEUE}" != "syn" ]]; then
  echo "ERROR: EDA licenses are only visible on LSF queue 'syn' (got '${QUEUE}')." >&2
  exit 2
fi

REPO_ROOT="$(git rev-parse --show-toplevel 2>/dev/null || pwd)"
cd "${REPO_ROOT}"

if [[ ! -f "${REPO_ROOT}/env/digital_env.sh" ]]; then
  echo "ERROR: env/digital_env.sh not found under ${REPO_ROOT}" >&2
  exit 2
fi

export DIGITAL_ENV_SKIP_GIT_WRITES=1
# shellcheck disable=SC1091
source "${REPO_ROOT}/env/digital_env.sh" >/dev/null

GIT_SHA="$(git rev-parse --short HEAD 2>/dev/null || echo unknown)"
RUN_TS="$(date -u +%Y%m%dT%H%M%SZ)"
RECEIPT_DIR="${REPO_ROOT}/out/logs/dv_single_receipts"
mkdir -p "${RECEIPT_DIR}"

declare -a CMD=()

case "${ACTION}" in
  flist)
    [[ -n "${MODULE}" ]] || { echo "ERROR: --module is required for flist" >&2; exit 2; }
    # Non-EDA bazel query runs locally.
    CMD=(bazel query "deps(//hw/rtl/${MODULE}:top)" --output=label)
    ;;
  lint)
    [[ -n "${MODULE}" ]] || { echo "ERROR: --module is required for lint" >&2; exit 2; }
    MEM="${MEM:-16G}"
    SLOTS="${SLOTS:-2}"
    CMD=(bsub -K -q "${QUEUE}" -n "${SLOTS}" -R "rusage[mem=${MEM}]" -R "span[hosts=1]" \
      bazel test --config=vcs "//hw/rtl/${MODULE}:lint_test")
    ;;
  comp)
    MEM="${MEM:-32G}"
    SLOTS="${SLOTS:-8}"
    CMD=(bsub -K -q "${QUEUE}" -n "${SLOTS}" -R "rusage[mem=${MEM}]" -R "span[hosts=1]" \
      simmer -t "${BENCH}:*" --simulator VCS --no-run)
    ;;
  sim)
    [[ -n "${TEST_NAME}" ]] || { echo "ERROR: --test is required for sim" >&2; exit 2; }
    MEM="${MEM:-16G}"
    SLOTS="${SLOTS:-4}"
    CMD=(bsub -K -q "${QUEUE}" -n "${SLOTS}" -R "rusage[mem=${MEM}]" -R "span[hosts=1]" \
      simmer -t "${BENCH}:${TEST_NAME}" --simulator VCS --timeout "${TIMEOUT_H}" \
      --uvm-max-quit-count "${UVM_MAX_QUIT}")
    if [[ -n "${SEED}" ]]; then
      CMD+=(--seed "${SEED}")
    fi
    if [[ "${WAVES}" == "1" ]]; then
      CMD+=(--waves)
    fi
    ;;
  *)
    echo "ERROR: unsupported action '${ACTION}'" >&2
    usage >&2
    exit 2
    ;;
esac

RECEIPT_FILE="${RECEIPT_DIR}/${RUN_TS}_${ACTION}_${BENCH}_${TEST_NAME:-${MODULE:-all}}.json"

python3 - "${RECEIPT_FILE}" "${ACTION}" "${REPO_ROOT}" "${GIT_SHA}" "${BENCH}" "${TEST_NAME}" "${MODULE}" "${SEED}" "${WAVES}" "${QUEUE}" "${DRY_RUN}" "${CMD[@]}" <<'PY'
import json, sys
receipt_path, action, repo_root, sha, bench, test_name, module, seed, waves, queue, dry_run = sys.argv[1:12]
cmd = sys.argv[12:]
payload = {
    "action": action,
    "repo_root": repo_root,
    "git_sha": sha,
    "bench": bench,
    "test": test_name or None,
    "module": module or None,
    "seed": seed or None,
    "waves": waves == "1",
    "lsf_queue": queue,
    "dry_run": dry_run == "1",
    "command": cmd,
    "status": "DRY_RUN" if dry_run == "1" else "STARTED",
}
with open(receipt_path, "w", encoding="utf-8") as fh:
    json.dump(payload, fh, indent=2)
    fh.write("\n")
if dry_run == "1":
    print(json.dumps(payload, indent=2))
PY

if [[ "${DRY_RUN}" == "1" ]]; then
  exit 0
fi

set +e
"${CMD[@]}"
RC=$?
set -e

python3 - "${RECEIPT_FILE}" "${RC}" <<'PY'
import json, sys, datetime
receipt_path, rc = sys.argv[1], int(sys.argv[2])
with open(receipt_path, "r", encoding="utf-8") as fh:
    data = json.load(fh)
data["exit_code"] = rc
data["status"] = "PASSED" if rc == 0 else "FAILED"
data["finished_at_utc"] = datetime.datetime.now(datetime.timezone.utc).isoformat()
with open(receipt_path, "w", encoding="utf-8") as fh:
    json.dump(data, fh, indent=2)
    fh.write("\n")
print(f"[dv_single receipt] {receipt_path} status={data['status']} exit_code={rc}")
PY

exit "${RC}"

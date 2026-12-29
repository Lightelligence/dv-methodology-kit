---
name: eda-env
description: >-
  Bootstrap the RHEL/LSF EDA shell environment in a checkout or worktree
  (e.g., sourcing the project's env script such as `env/digital_env.sh` to load
  EDA modules and Python tooling) and run license-consuming EDA tools (verdi,
  npi, vcs, simv, urg, vcf, jaspergold, dc_shell, spyglass) strictly under the
  licensed LSF queue (`bsub -q syn`). Use when entering a new worktree, when an
  EDA tool is 'command not found', or before invoking any licensed EDA tool.
---

# EDA Environment & LSF Execution Mechanics (`eda-env`)

Shell and LSF execution mechanics for RHEL/LSF ASIC DV workspaces. Project-specific paths and queue defaults live in the active adapter profile (e.g., `adapters/xinanriver/profile.json`).

## Step 1: Bootstrap the Worktree Environment First

On entering any new shell, checkout, or worktree, source the project environment script from the repository root (for XinAnRiver: `env/digital_env.sh`):

```sh
source env/digital_env.sh
```

What this typically sets up:
- `PROJ_DIR` (verify `echo "$PROJ_DIR"` matches `git rev-parse --show-toplevel`)
- Python >= 3.7 runtime (e.g., conda env) and EDA module paths (`VCS_HOME`, `VERDI_HOME`, `SIMRESULTS`)
- Required EDA tool modules — no separate manual `module load` needed once sourced

## Step 2: License-Consuming Tools Always Run Under LSF `syn`

EDA licenses are visible only on the licensed compute queue (default `syn`; check adapter `profile.json` `lsf.queue`). **Never** run licensed EDA binaries directly on a login host or on unlicensed queues (`interactive`, `sim` fail with `No license key`).

| Tool | Batch Command | Interactive / GUI |
| :--- | :--- | :--- |
| `vcs` / `vlogan` | `bsub -q syn vcs ...` | `bsub -Is -q syn ...` |
| `simv` | `bsub -q syn ./simv ...` | `bsub -Is -q syn ...` |
| `verdi` / `npi` | `bsub -q syn npi ...` | `bsub -Ip -q syn verdi ...` |
| `urg` | `bsub -q syn urg ...` | `bsub -Is -q syn ...` |
| `vcf` / `jaspergold` | `bsub -q syn vcf ...` | `bsub -Ip -q syn ...` |
| `dc_shell` / `spyglass` | `bsub -q syn dc_shell ...` | `bsub -Ip -q syn ...` |

### Mandatory LSF & Storage Rules
1. **No login-host `/tmp` for LSF jobs**: compute nodes cannot see login-host `/tmp`. Keep VDBs, work dirs, caches, and reports on shared NFS storage with absolute paths.
2. **Shared VCOMP safety**: never pass `--dir-suffix` to fork `<bench>__VCS_VCOMP` or delete/recompile VCOMP while simulations are queued or running.
3. **Project MCP & Check-Menu policy still applies**: this skill covers shell mechanics only. Route builds and simulations through the configured project tools. For waveform and VDB queries follow the [xverif plugin checks](../../integrations/xverif.md). Verify LSF placement and avoid double submission. Never launch simulation, regression, coverage, synthesis, or CDC without explicit engineer selection.

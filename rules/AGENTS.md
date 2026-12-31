# ASIC DV Flow Guardrails (`dv-methodology-kit`)

These rules apply whenever `dv-methodology-kit` is active. They complement project `AGENTS.md` / `.claude/CLAUDE.md` without overriding stricter project gates.

## 1. Evidence-First Discipline (Facts vs Hypotheses)
- Always separate **Confirmed Facts** (backed by exact file:line, commit SHA, seed, simulator, run ID, timestamp, and signal value) from **Hypotheses** (unverified theories).
- Never claim a lint, compile, simulation, or waveform check passed unless it was actually executed and its log/artifact was inspected in the current session.
- Compile-only (`dv_comp` / `--no-run`) never counts as simulation validation.

## 2. Deterministic First Pass (No Raw Log / Wave Dumps)
- Never `cat` or blindly dump large VCS/UVM simulation logs into context. Run `skills/dv-triage-debug/scripts/parse_vcs_log.py` first to extract the first causal error, timestamp, seed, and UVM hierarchy into compact JSON, then read targeted line slices only as needed.
- For FSDB waveform debug, never dump wide signal lists or long time windows. Use `xverif` (`xdebug`) with a bounded signal set (3–8 signals) and bounded time window around $T_{\text{err}}$ to trace backward to First Divergence.

## 3. RHEL / LSF Execution & Shared VCOMP Safety
- Never invoke license-consuming EDA tools (`vcs`, `vlogan`, `vhdlan`, `simv`, `verdi`, `urg`, `vcf`, `jaspergold`, `dc_shell`, `spyglass`) directly on a login host.
- EDA licenses are visible only on the licensed LSF queue (default `syn`; override via project `.dv-kit/profile.json` or `DV_KIT_LSF_QUEUE`). Use `soc-build-bazel` or an approved project LSF wrapper for builds and simulations. For FSDB/VDB database queries use the standalone `xverif` MCP plugin (installed separately via `Lightelligence/dv-plugins`) only after confirming LSF placement on the licensed queue. A registered server alone does not establish placement.
- Never fork the shared `<bench>__<SIM>_VCOMP` database with `--dir-suffix`, and never recompile or delete VCOMP while a simulation on that bench is queued or running.
- Keep VDB, cache, and report paths on shared storage (never login-host `/tmp` for LSF compute jobs).

## 4. No Silent Simulation / No Checker Weakening
- Editing DV/RTL/SVA code does **not** authorize running simulation or regression. After code edits, present a concise **Check Menu** (defaulting to inspection/lint/compile recommendations) and wait for explicit engineer selection before launching `sim` or `regress`.
- Never "fix" a failing test by deleting, commenting out, or weakening assertions, scoreboard comparisons, protocol checkers, or adding unjustified waivers/exclusions. Any waiver/exclusion requires explicit engineer approval and written root-cause evidence.
- Keep edits minimal and scoped. Do not modify vendor RTL/VIP or generated outputs in place.

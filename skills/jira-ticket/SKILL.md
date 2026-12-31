---
name: jira-ticket
description: >-
  Create and manage Jira tickets for DV/RTL bugs and tasks via the registered
  `atlassian-dc` Jira MCP tools with enforced project conventions, duplicate
  checking, assignee lookup, graded DV evidence formatting, and mandatory
  pre-creation confirmation. Use when filing, creating, or logging a Jira issue,
  bug, or task.
---

# Jira Ticket Workflow (`jira-ticket`)

File and manage Jira issues using the registered `atlassian-dc` Jira MCP tools (discover exact tool prefix from the host tool list, e.g., `jira_search`, `jira_search_assignable_users`, `jira_get_create_fields`, `jira_create_issue`, `jira_link_to_epic`). Never invent a separate Jira client or fake attachment uploads.

## Project Conventions (Read from Project Profile or Live Jira Schema)

Load project-specific Jira settings from the consuming project's `.dv-kit/profile.json` (`jira` section; see `templates/project_profile.example.json`) if present — including `project_key`, `base_url`, `issue_types`, `components` (preserving any exact trailing spaces or casing required by Jira), and `default_priority`.

When no project profile is present, query `jira_get_all_projects`, `jira_get_project_components`, and `jira_get_create_fields` first instead of guessing project keys or component names. Never set Reporter manually (defaults to the active MCP session user).

## Workflow

1. **Gather confirmed facts** (never fabricate fields):
   - `summary`: concise, module-prefixed lowercase style (e.g., `glb_ctl d2d_intr_gen issue`).
   - `issue_type`: ask if unclear (default suggestion `Bug` for defects, `Task` for work items).
   - `component`: select from the project's component list matching the affected module.
   - Optional: `description`, `assignee`, `priority`, `labels`, `parent` (epic).
2. **Duplicate Check Before Drafting** (prevent duplicate regression tickets):
   - Query `jira_search` scoped to `project = <KEY> AND statusCategory != Done` with the affected module, first-error signature, or testcase name.
   - If an open matching ticket exists, show its key/URL and ask the engineer whether to update/comment on it instead of filing a duplicate.
3. **Resolve Assignee**:
   - Call `jira_search_assignable_users` scoped to `project_key` and use the returned `account_id`/`name`.
4. **Draft the Evidence-Graded Markdown Description**:
   - Ping the owner on the first line (`~username`).
   - State the defect attribution clearly (**RTL Bug / DV TB Bug / GLS Netlist-Lib Bug / Wave False-Pass / Perf Regression**) and follow strict evidence grading: **never write structural inference or unverified log guesses as "waveform-confirmed"**.
   - Include verified reproduction evidence matching the bug class:
     - **RTL / DV Simulation Bug** (from `dv-triage-debug` / `templates/bug_report.md`): testcase, seed, simulator (`VCS`), commit SHA, exact shared log/FSDB path, and concise first-error signature.
     - **GLS Bug** (from `netlist-structural-check` / `reset-release-settle-check`): compiled netlist path, `stdcell.v` path + quoted UDP line, LEC status, SDF/timing flag status, and waveform phase timestamp.
     - **Wave False-Pass Bug** (from `wave-inspector`): VP ID / testpoint, `source_stat` (`bytes`, `mtime_ns`), falsified physical assertion, exact signal path + timestamp + observed value.
     - **Perf Regression Bug** (from `dv-perf-closure`): `requirement_id`, `slot_id`, measured value vs approved threshold, and evidence report path.
   - **Screenshots / Attachments**: check whether a Jira attachment upload tool exists in the active MCP schema. If none is available, tell the engineer to attach the image manually in Jira — **never** upload it to Confluence instead or claim it was attached.
5. **Mandatory Confirmation Before Creating**:
   - Present the complete ticket preview (`project_key`, `summary`, `issue_type`, `component`, `assignee`, `priority`, `description`) and wait for explicit user approval before calling `jira_create_issue`.
6. **Create & Report Back (or Graceful Fallback)**:
   - Call `jira_create_issue` with validated `additional_fields` (`components`, `priority`, optional `parent` / `jira_link_to_epic`) and report the created issue key and browse URL.
   - If the Jira MCP server is unavailable or unauthenticated, output the complete ready-to-paste Markdown ticket draft and report the exact blocker — **never** claim a ticket was created.

## Guardrails
- Never batch-create tickets without explicit instruction.
- Never transition, close, or comment on existing tickets unless asked.
- Never paste credentials, license keys, or raw multi-MB full logs into Jira descriptions — include only concise first-error excerpts and shared NFS paths.
- If any field fails validation, inspect `jira_get_create_fields` for the project rather than guessing.

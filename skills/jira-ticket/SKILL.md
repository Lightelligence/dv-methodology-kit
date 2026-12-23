---
name: jira-ticket
description: >-
  Create and manage Jira tickets for DV/RTL bugs and tasks via the registered
  `atlassian-dc` Jira MCP tools with enforced project conventions, assignee
  lookup, evidence formatting, and mandatory pre-creation confirmation. Use
  when filing, creating, or logging a Jira issue, bug, or task.
---

# Jira Ticket Workflow (`jira-ticket`)

File and manage Jira issues using the registered `atlassian-dc` MCP tools (e.g., `kit_atlassian-dc`: `jira_search_assignable_users`, `jira_get_create_fields`, `jira_create_issue`, `jira_link_to_epic`). Never invent a separate Jira client or fake attachment uploads.

## Project Conventions (Read from Adapter Profile)

Load project-specific Jira settings from the active adapter `profile.json` (`jira` section). For XinAnRiver (`adapters/xinanriver/profile.json`), the defaults are:
- **Project key**: `XINANRIVER` (do not ask when working in XinAnRiver)
- **Issue types**: `Bug`, `Task`, `Story`, `Epic`, `Requirement`, `ECO`, `Sub-task`
- **Components**: `CPU`, `EMU`, `Ethernet`, `Fab`, `NOC`, `PCIE`, `Peripherals`, `TOP`, `UCIE ` *(preserve the trailing space on `UCIE `)*
- **Priorities**: `Highest`, `High`, `Medium`, `Low`, `Lowest` (default `Medium`)
- **Reporter**: current MCP session user (do not set manually)
- **Browse URL**: `https://jira.int.lightelligence.co/browse/<KEY>`

For other projects, read that project's adapter `profile.json` or query `jira_get_all_projects` / `jira_get_project_components` / `jira_get_create_fields` first.

## Workflow

1. **Gather confirmed facts** (never fabricate fields):
   - `summary`: concise, module-prefixed lowercase style (e.g., `glb_ctl d2d_intr_gen issue`).
   - `issue_type`: ask if unclear (default suggestion `Bug` for defects, `Task` for work items).
   - `component`: select from the project's component list matching the affected module.
   - Optional: `description`, `assignee`, `priority`, `labels`, `parent` (epic).
2. **Resolve assignee**:
   - Call `jira_search_assignable_users` scoped to `project_key` and use the returned `account_id`/`name` (e.g., XinAnRiver `@xztech.ai` accounts).
3. **Draft the Markdown description**:
   - Ping the owner on the first line (`~username`).
   - Provide a numbered list of concrete findings with module/file paths in backticks.
   - For simulation/DV bugs, include verified reproduction evidence: **test name, seed, simulator, commit SHA, exact log/FSDB path, and first-error signature** (matches `templates/bug_report.md`).
   - **Screenshots / Attachments**: check whether a Jira attachment upload tool exists in the active MCP schema. If none is available, tell the engineer to attach the image manually in Jira — **never** upload it to Confluence instead or claim it was attached.
4. **Mandatory Confirmation Before Creating**:
   - Present the complete ticket preview (`project_key`, `summary`, `issue_type`, `component`, `assignee`, `priority`, `description`) and wait for explicit user approval before calling `jira_create_issue`.
5. **Create & Report Back**:
   - Call `jira_create_issue` with validated `additional_fields` (`components`, `priority`, optional `parent` / `jira_link_to_epic`).
   - Report the created issue key and browse URL.

## Guardrails
- Never batch-create tickets without explicit instruction.
- Never transition, close, or comment on existing tickets unless asked.
- If any field fails validation, inspect `jira_get_create_fields` for the project rather than guessing.

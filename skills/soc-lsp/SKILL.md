---
name: soc-lsp
description: >-
  Bounded SystemVerilog/Verilog source navigation and static diagnostics via
  the registered `soc-lsp` MCP server (Verible LSP). Use first when locating
  SV/UVM symbols, definitions, references, hovers, or syntax diagnostics across
  RTL and DV benches before falling back to text search.
---

# SystemVerilog Source Navigation (`soc-lsp`)

Use the registered `soc-lsp` MCP server (e.g., `kit_soc-lsp`, backed by `verible-verilog-ls`) as the first-line static navigation tool for SystemVerilog/Verilog (`.sv`, `.svh`, `.v`, `.vh`) files.

## Core Rule: Indexing Is Not Sign-off
- `soc-lsp` provides bounded lexical/AST navigation and syntax diagnostics only.
- It does **not** perform full VCS preprocessing, elaboration, or simulation sign-off, and an empty reference search does not prove absence (macros, generated files, or unindexed filelists can hide hits).
- Always pair `soc-lsp` with bounded text/regex search (`batch_search` / `rg`) for `BUILD`, `.bzl`, `.rdl`, `.yaml`, macros, or unindexed paths.

## Registered MCP Tools & Recommended Flow

1. **Check index health first**:
   - `index_status()` — verify whether the workspace filelist index is active and which filelist is loaded.
2. **Configure index if needed** (using generated filelists — never hand-edit generated filelists):
   - `configure_sys_tb_index()` — configure index from the project's top system bench outputs (e.g., `//hw/dv/project_benches/sys/tb:sys_tb`).
   - `configure_index(filelist_path)` — index a specific module/subsystem `.f` filelist.
3. **Navigate with bounded pagination** (respect `offset`, `limit`, `expected_snapshot`):
   - `document_symbols(file_path, offset, limit, name_filter, expected_snapshot)` — list classes, modules, tasks, functions, and ports in a file.
   - `go_to_definition(file_path, line, column, ...)` — jump from usage to declaration.
   - `find_references(file_path, line, column, include_declaration, ...)` — find callers/usages across indexed files.
   - `hover(file_path, line, column)` — inspect symbol signature/type at cursor.
   - `get_diagnostics(file_path, ...)` — fast static syntax/parse check after edits (does not replace `soc_lint` or `soc_comp`).

## Fallback & Escalation
- If `soc-lsp` reports a file is outside the active index or misses macro-expanded names, fall back to scoped `batch_search` / `rg` and check the owning `BUILD` file to verify compile membership.
- After any RTL/DV edit, use `get_diagnostics` as a quick local sanity check, then offer `soc_lint` / `soc_comp` via the Check Menu.

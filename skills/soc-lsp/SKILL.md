---
name: soc-lsp
description: >-
  Bounded SystemVerilog/Verilog source navigation and static diagnostics via
  the registered `soc-lsp` MCP server (Verible LSP). Use first when locating
  SV/UVM symbols, definitions, references, hovers, or syntax diagnostics across
  RTL and DV benches before falling back to text search (`batch_search` / `rg`).
---

# SystemVerilog Source Navigation (`soc-lsp`)

Use the registered `soc-lsp` MCP server (discover exact prefix from the host tool list, e.g., `kit_soc-lsp`, backed by `verible-verilog-ls`) as the first-line static navigation tool for SystemVerilog/Verilog (`.sv`, `.svh`, `.v`, `.vh`) files.

## Core Rules: Indexing Is Not Sign-off

1. **AST Navigation != VCS Elaboration**: `soc-lsp` provides bounded lexical/AST navigation and syntax diagnostics only. It does **not** perform full VCS preprocessing, elaboration, or simulation sign-off.
2. **Known Verible LSP Blind Spots (UVM Macros & Vendor IP/VIP)**:
   - Heavy **UVM macros** (`` `uvm_component_utils ``, `` `uvm_field_* ``, `` `uvm_do_* ``), project assertion macros (`` `DV_CHECK_* ``), token-pasted identifiers, and `include` chains frequently cause false-positive Verible diagnostics or missed `find_references` hits. **VCS `soc_comp` is always the compile ground truth.**
   - **Vendor IP / Encrypted VIP**: do not rely on `soc-lsp` diagnostics to report style or syntax issues on vendor IP / encrypted VIP files; in-house coding rules apply strictly to in-house code only.
3. **Pair with Text/Regex Search**: an empty `find_references` result does **not** prove absence. Always pair `soc-lsp` with scoped `batch_search` / `rg` for `BUILD`, `.bzl`, `.rdl`, `.yaml`, macros, or unindexed paths.

## Registered MCP Tools & Recommended Flow

1. **Check index health first**:
   - `index_status()` — verify whether the workspace filelist index is active and which filelist is loaded.
2. **Configure index if needed** (use generated filelists — never hand-edit generated filelists):
   - `configure_sys_tb_index()` — configure index from the project's top system bench target (see `adapters/<project>/profile.json` `bazel.sys_tb_target`).
   - `configure_index(filelist_path)` — index a specific module/subsystem `.f` filelist (generated via `soc_flist`).
3. **Navigate with bounded pagination** (respect `offset`, `limit`, `expected_snapshot`):
   - `document_symbols(file_path, offset, limit, name_filter, expected_snapshot)` — list classes, modules, tasks, functions, and ports in a file.
   - `go_to_definition(file_path, line, column, ...)` — jump from usage to declaration.
   - `find_references(file_path, line, column, include_declaration, ...)` — find callers/usages across indexed files.
   - `hover(file_path, line, column)` — inspect symbol signature/type at cursor.
   - `get_diagnostics(file_path, ...)` — fast static syntax/parse check after edits.

## Zero-License Local Pre-Flight & Escalation

- After editing in-house DV `.sv`/`.svh` files, run the **zero-license local dual check**:
  1. `soc-lsp.get_diagnostics(file_path)` for immediate AST/parse sanity;
  2. `python3 skills/dv-dev/scripts/check_dv_diff.py` for lowRISC DV style & anti-fake-pass static checks (in-house files only; automatically skips vendor/VIP).
- If `soc-lsp` reports a file is outside the active index or misses macro-expanded names, fall back to scoped `batch_search` / `rg` and inspect the owning `BUILD` file to confirm compile membership.
- After local checks pass, offer `soc_comp` (DV) or `rtl_lint` (RTL-only) via the Check Menu.

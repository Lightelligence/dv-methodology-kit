# Querying the xverif plugin

Install [Lightelligence/xverif](https://github.com/Lightelligence/xverif/blob/master/doc/plugin.md)
in the same agent host as this kit. It supplies the MCP service, skills, Python
environment and native tool selection. The kit supplies the DV checks and reports.
Offline analysis works without the plugin.

## Host and placement checks

1. Use the host's tool list to find the **xverif plugin**. Match the tool names
   below inside its namespace. The host may add a prefix. Use the same provider
   and session throughout a query. If two providers expose the same tools,
   resolve the duplicate before opening a database.
2. For a license-free smoke test call `xverif_bit_convert` with `value="8'hA5"`
   and check for decimal 165. This checks MCP connectivity only.
3. For XinAnRiver, source `env/digital_env.sh` and verify the project versions in
   `env/stools.yaml`. Ensure the **plugin process** inherits
   `XVERIF_MCP_BACKEND=lsf` and `XVERIF_LSF_SESSION_QUEUE=syn` before starting
   the host. The standalone server defaults to direct execution. Confirm the
   runtime, scheduler placement and shared paths with the plugin's admin tools.
   Passing a queue name alone does not select LSF. Do not issue licensed queries
   on a login host or wrap an LSF-backed call in a second submission.
4. If the provider, database format, runtime or placement cannot be verified,
   report the blocked operation and retain available offline evidence. Never
   substitute a shell invocation or a different run. A missing signal or
   truncated response is an evidence gap.

## Waveform and design evidence

After placement checks, follow the installed `xverif` skill and discover actions
with `xverif_tools`. Use `xverif_debug_get_schema` for the specific action.
Open `xverif_debug_session_open` with a unique name and an exact completed
`fsdb` path. Include the matching `daidir` for combined design queries and
the run manifest when available. Verify the returned identity before use.

Send actions via `xverif_debug_query` with the returned `session_id` and
schema-defined `args`. Start with `scope.list`, then use `value.at` for
point samples and `signal.changes` for bounded transitions. Use
`protocol.handshake.inspect` for ready/valid evidence. Check clock, reset,
time units and window limits. Save exact paths, times, values and truncation
status. Always close that session with `xverif_debug_session_close` on exit.
Report cleanup errors with the session ID and defer recovery to the owner.

For VDBs follow [coverage closure](../skills/dv-coverage-closure/SKILL.md).
For independent performance checks follow [performance review](../skills/dv-perf-review/SKILL.md).
Waveform observations cannot change the frozen plan or substitute for a run record.

## Migration from 0.5.0

The kit no longer has an MCP launcher or a shared installation directory.
Select self-contained or shared runtime in the xverif plugin. Do not register
its server separately in the kit. Review any old manual MCP registrations and
project skill links before enabling the plugin. Retire only confirmed duplicates
through their owner. The installer leaves them intact, including during uninstall.

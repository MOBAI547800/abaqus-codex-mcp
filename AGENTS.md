# Repository guidance

## Scope

This repository implements a local STDIO MCP server for OpenAI Codex and Abaqus.
Keep Abaqus execution local and constrain every file operation to
`ABAQUS_MCP_WORKSPACE_DIR`.

## Required checks

Before submitting changes:

```powershell
.\.venv\Scripts\python.exe -m pytest tests -v
```

For packaging or dependency changes, reinstall into a clean virtual environment
and run the MCP protocol tests in `tests/test_cli.py`.

## Safety rules

- Never add an arbitrary shell execution tool.
- Never use `shell=True`.
- Validate user-provided paths through `security.validate_path`.
- Mark tools accurately with MCP read/write/destructive annotations.
- Keep explicit `confirmed=true` gates for background submission, synchronous
  solving, and file deletion.
- Keep `run_script` approval bound to the current SHA-256 and block high-risk
  AST findings by default. Never describe this as an OS sandbox.
- Keep ODB selectors in JSON payloads consumed by the fixed worker; never insert
  user strings into Python source.
- Persist job state atomically and prefer `job_id` for nested or duplicate jobs.
- Do not claim a live Abaqus result from mocked tests.
- Keep polishing model construction and contact extraction in fixed workers
  driven by JSON payloads. Never interpolate user values into Python source.
- A polishing calibration is successful only after an independent final job
  passes G0-G7, including three-force balance and energy/penetration checks.
- The fixed polishing workers require licensed Abaqus and are excluded from
  ordinary CPython coverage; validate them through the explicit live gate.

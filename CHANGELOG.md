# Changelog

All notable changes to this project will be documented in this file.

## [0.5.0] — 2026-07-30

### Added

- Rigid-equivalent two-station polishing-quality pipeline with periodic surface state
- Direct roundness, straightness, `Ra`, removal-efficiency, and qualified-area outputs
- `simulate_polishing_quality` as the fifteenth MCP tool with content-bound approval
- Ideal, synthetic, and measured initial surfaces; four pressure-kernel choices
- Preston-power removal, roughness surrogate, calibration CSV fitting, and explicit
  `CALIBRATED` / `UNVERIFIED` status propagation
- Conservative workspace cleanup inventory, dry-run plan, archive, SHA confirmation,
  change revalidation, and receipts
- Three real Abaqus 2025 rigid-contact verification jobs for 30 N, 20 N, and combined loading

### Changed

- Legacy flexible-belt builder and force calibrator remain available but are labeled legacy
- Package coverage gate increased from 75% to 80%
- Package version increased to 0.5.0

### Validation

- The D26 × L160 mm, 80 mm-zone example produces all required output files and four metrics
- Uncalibrated example `Ra` and efficiency remain `UNVERIFIED`
- Real rigid-contact RF errors are below 0.001%; contact locations and width order pass

## [0.4.0] — 2026-07-27

### Added

- Strict `DualBeltPolishingConfig` schema with fixed mm/N/s/MPa/tonne units
- Pure-Python open-belt geometry, mirroring, rotation, lineage, and force metrics
- Fixed JSON-driven Abaqus builder and contact-metrics workers
- `build_dual_belt_polishing_model` with SHA-256 two-stage confirmation
- `calibrate_contact_force` with zero check, adaptive bracket, protected
  secant/bisection iteration, cache/resume state, and independent final jobs
- G0-G7 quality gates covering geometry, mesh, pretension, zero load,
  calibration response, target force, force balance, energy, penetration, and pressure
- Dual-station examples and Chinese modeling/calibration documentation

### Safety

- User values remain JSON data and are never inserted into Python worker source
- Project publication and calibration state are atomic and workspace-confined
- Mocked tests cannot produce a live calibration success claim
- CAE-producing builders run in the noGUI CAE kernel and receive a bounded
  model-build timeout; ordinary `abaqus python` cannot import `mdb`

### Fixed

- Kept the closed shell-belt winding direction continuous around the long
  large-pulley arc
- Located each station from the actual inclined external tangent at the
  workpiece mid-plane instead of assuming a pulley-radius offset
- Scoped general contact to the six intended belt/pulley and belt/workpiece
  interfaces and added lateral belt guidance
- Hash the generated CAE/INP artifact rather than only the normalized config

### Known validation blockers

- Abaqus 2025 independent reruns reached 30.000912 N (rough) and 20.000816 N
  (fine), so G6 passes
- G3 remains failed because the default pretension baseline is not achieved
- G7 remains failed because `CPRESS * CNAREA` does not close with support/frame
  reactions within 5%; no full calibration success is claimed
- The final `create_cae=true` import exceeded its 1800 s bounded timeout; INP
  generation and Standard solves are verified, but CAE artifact creation is not

## [0.3.0] — 2026-07-27

### Added

- Static ODB worker with JSON payloads and unique temporary sessions
- Atomic CSV publication with explicit overwrite control
- Persistent job registry and stable `job_id` resolution
- Background `submit_job` and synchronous `run_job`
- SHA-256-bound script approval, AST risk screening, and generation manifests
- Package/source identity in `check_environment`
- Windows GitHub Actions CI for Python 3.10 and 3.14 with coverage, build, and
  wheel-install gates

### Fixed

- Honored the configured background startup probe deadline while still returning
  early after explicit `.lck`/`.sta`, launcher failure, or a stable-running window
- Saved background jobs as `pending` before launching Abaqus and retained
  `failed_to_start` records and launcher diagnostics after startup failures
- Reconciled non-zero synchronous launcher exits as `failed` when no stronger
  status-file evidence exists
- Resolved `import` and `from ... import` aliases during AST risk screening,
  including `pathlib.Path.unlink` and `pathlib.Path.rmdir`
- Removed ODB selector interpolation from Python source
- Corrected HistoryOutput `(time, value)` iteration
- Applied instance subsets and separated field components from invariants
- Added per-component tensor/vector CSV columns and statistics
- Made frame, region, instance, CPU, timeout, and duplicate-job errors diagnostic
- Terminated owned Windows process trees after synchronous timeouts

### Security

- High-risk scripts are disabled by default
- Internal state and manifests use atomic writes
- Documentation now states that script controls are not an OS sandbox

## [0.2.0] — 2026-07-27

### Added

- OpenAI Codex `config.toml` example and Windows installation script
- Codex-oriented MCP server instructions
- Read/write/destructive MCP tool annotations
- Chinese local deployment guide
- Upstream provenance and repository guidance
- Missing `.sta`, `.msg`, and `.dat` parser fixtures

### Fixed

- Support the documented `ABAQUS_COMMAND` variable while retaining the prefixed alias
- Require explicit `confirmed=True` for `run_script`
- Declare the direct `pydantic-settings` dependency
- Make the clean-clone test suite reproducible
- Prevent inherited Abaqus output handles from blocking nested MCP STDIO calls
- Reject generated-script model names and parameters that could inject Python
- Honor `ABAQUS_MCP_ALLOW_OVERWRITE=false` when generating scripts

### Changed

- Package distribution name is now `abaqus-codex-mcp`
- Removed unrelated polishing-analysis artifacts from the reusable MCP distribution

## [0.1.0] — 2026-07-09

### Added

- Initial release of Abaqus MCP Server
- 11 MCP tools for complete Abaqus FEM workflow automation
- `check_environment` — verify Abaqus installation and configuration
- `validate_workspace` — set up and validate workspace directory structure
- `generate_script` — generate Abaqus Python modeling scripts (cantilever beam, modal, contact, static)
- `run_script` — execute Python scripts via Abaqus bundled Python interpreter
- `submit_job` — submit `.inp` files for analysis with CPU control
- `job_status` — check job progress from `.sta` and `.lck` files
- `read_job_logs` — read and parse `.sta`, `.msg`, `.dat`, `.log` files with automatic error/warning extraction
- `extract_odb_summary` — extract ODB metadata (steps, frames, instances, field outputs)
- `extract_field_output` — extract field output (stress, displacement, strain) as CSV
- `extract_history_output` — extract history output (energy, forces, displacement history) as CSV
- `clean_job` — remove intermediate job files while preserving `.odb`, `.inp`, `.cae`
- Workspace sandboxing — all file operations scoped to configurable workspace directory
- Path traversal protection — blocks `../` and absolute path escapes
- Dangerous character rejection for shell injection prevention
- Confirmation gates on destructive operations (`submit_job`, `clean_job`)
- Output truncation to prevent token blowout
- ODB extraction via generated Abaqus Python scripts using `odbAccess`
- Windows subprocess support — correct `cmd.exe /c call abaqus.bat` handling
- 85 tests across 6 test files covering security, CLI, log parsing, ODB extraction, and config

[0.1.0]: https://github.com/user/abaqus-mcp-server/releases/tag/v0.1.0

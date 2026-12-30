# 0.6.0

恢复 0.5.9 工作台，增加本地 MCP 与离线图版，统一收藏与导出校验。

# Changelog

## 0.5.9 - 2026-05-09

- Added a web UI AI configuration entry point. When no API key is configured, the app now shows `AI 未配置 · 本地扩展` instead of silently relying on fallback behavior.
- Added `/api/ai/status` and `/api/ai/configure` so users can choose DeepSeek, Claude, or GPT/OpenAI and enter only an API key.
- Added generic AI provider runtime config while preserving the old `DEEPSEEK_SKIP=1` raw-only contract.
- `app/llm.py` now supports DeepSeek, Claude, and GPT/OpenAI keyword expansion, and still falls back to local keyword expansion if the provider is missing or fails.
- Startup diagnostics now print the current AI mode separately from Pinterest and source status.
- Updated `.env.example`, configuration wizard, README/config docs, and tests for the new AI provider flow.

## 0.5.8 - 2026-05-09

- Fixed configuration-time Pinterest validation falsely reporting failure with `[config] Pinterest auth: cookie loaded via env (pending validation)`.
- `scripts/check_pinterest_auth.py --validate --json` now keeps both stdout and stderr machine-safe: stdout contains only JSON and stderr stays empty for startup diagnostics.
- This prevents Windows PowerShell `$ErrorActionPreference = "Stop"` from treating harmless stderr startup diagnostics as a validation exception.
- Added regression coverage to ensure JSON validation output does not leak `[config]` diagnostics to stdout or stderr.

## 0.5.7 - 2026-05-09

- Fixed the dedicated Pinterest login helper getting stuck after reading a cookie because candidate-cookie validation could fail with `ModuleNotFoundError`.
- The helper now guarantees the project root is on `sys.path` even when launched from the `scripts` directory inside a ZIP package.
- Candidate-cookie validation now updates the live `app.config` values for the probe and restores them afterwards, avoiding brittle module re-import behavior.
- Validation errors now include a sanitized detail string while still masking cookie values.
- Added regression coverage for running the helper from the `scripts` directory and for validating candidates when only `scripts` is initially on `sys.path`.

## 0.5.6 - 2026-05-09

- Fixed a false-positive Pinterest dedicated login state where a stale `_pinterest_sess` left in the isolated browser profile could be reported before the user actually logged in.
- The dedicated login helper now validates candidate cookies against Pinterest before returning success; stale or invalid cookies keep the helper waiting for a fresh login.
- Clarified configuration output so "cookie read" is not presented as final success unless live validation returns `auth_ok`.
- Added a clickable Pinterest status chip in the web UI. Invalid/missing auth opens the local configuration window; valid auth triggers a re-test.
- Added `/api/pinterest/configure` and runtime `.env` reload for `/api/pinterest/test`, so reconfiguration can be picked up without restarting the server.
- Added regression tests for stale profile cookies, candidate-cookie validation, clickable reconfiguration, and runtime cookie reload.

## 0.5.5 - 2026-05-09

- Fixed Pinterest dedicated login detection when Edge/Chrome rejects the DevTools WebSocket handshake.
- Suppressed the default WebSocket `Origin` header when connecting to the local DevTools endpoint.
- Added local debug origin allowlist flags to the dedicated browser launch command.
- Added a fallback path that reads `_pinterest_sess` from the isolated dedicated profile cookie database when CDP is unavailable.
- Added regression tests for CDP origin handling and profile-cookie fallback.

## 0.5.4 - 2026-05-09

- Reworked Pinterest runtime diagnostics so cookie presence is no longer treated as proof of successful login.
- Added source status APIs: `/api/source-status`, `/api/pinterest/status`, and `/api/pinterest/test`.
- Added Pinterest status classes for missing env, missing cookie, loaded-but-unverified cookie, auth failure, expired cookie, network failure, parser failure, rate limit, and disabled states.
- Hardened search fallback: Pinterest failures are isolated and Local/optional sources continue to run.
- Added frontend source diagnostics and clearer Pinterest status display.
- Updated startup/configuration scripts, `.env.example`, README, and config guides for safer Pinterest setup.
- Added `.gitignore` rules for `.env`, browser profiles, databases, cached images, and exports.

## 0.5.3 - 2026-05-08

- Added Pinterest dedicated login helper (`scripts/pinterest_login_helper.py`) using an isolated browser profile and DevTools Protocol cookie capture.
- First-run configuration now falls back to the dedicated login helper when system browser cookie scanning fails.
- Added `websocket-client` dependency for DevTools WebSocket communication.
- Updated release packaging rules to exclude `data/browser_profile` private login state.
- Added real-time helper progress prompts during dedicated login flow (startup, browser/profile/port, connection status, and polling progress).
- Fixed helper/config interaction so progress logs no longer break JSON parsing (`stderr` for logs, `stdout` for machine-readable JSON).

## 0.5.2 - 2026-05-08

- Added a shared Pinterest auth detector module used by both configuration and runtime startup.
- First-run configuration now auto-detects Pinterest login state on Edge/Chrome/Firefox/Brave/Chromium and shows per-browser failure reasons.
- Added `scripts/check_pinterest_auth.py` for JSON status checks and explicit exit codes.
- Updated `configure.bat` to bootstrap `.venv` and install `requirements.txt` before running configuration checks.
- Updated configuration docs to clarify Chrome support and common Windows detection failures.

## 0.5.1 - 2026-05-08

- Fixed startup when `127.0.0.1:8000` is already occupied.
- `start.bat` now automatically selects the first free port from `8000` to `8020`.
- `run.py` now accepts `HOST` and `PORT` environment variables for development runs.
- Updated user-facing startup notes to explain the automatic port fallback.

## 0.5.0 - 2026-05-08

- Improved local keyword expansion when no DeepSeek API key is configured.
- Clarified raw-only search as an explicit advanced option.
- Added Pinterest authentication status diagnostics.
- Added frontend Pinterest login status indicator.
- Added low-result warnings for unauthenticated Pinterest or single-query searches.

## 0.4.2 - 2026-05-08

- Fixed first-run configuration behavior when no DeepSeek API key is provided.
- No API key now defaults to local keyword expansion instead of raw-only search.
- Clarified `DEEPSEEK_SKIP=1` as "skip all expansion and use raw input only".

## 0.4.1 - 2026-05-08

- Improved first-run configuration guidance with Chinese prompts.
- Added Chinese comments to generated `.env` files so users can understand each configuration item later.
- Added Chinese explanatory comments to `.env.example`.

## 0.4.0 - 2026-05-08

- Added a versioned release workflow for the Windows ZIP tool package.
- Added `VERSION`, `CHANGELOG.md`, `RELEASE_NOTES.md`, and `docs/DEV_LOG.md`.
- Reorganized AI collaboration documents around `README.md`, `AGENTS.md`, `CODEMAP.md`, `TASKS.md`, and `HANDOFF.md`.
- Kept user-facing first-run files separate from AI collaboration documents.
- Updated release package rules to exclude private local state, caches, screenshots, history databases, cached images, and exported ZIPs.

### Known limitations

- The package is still a Windows source tool package, not a standalone exe.
- Pinterest related-pin results may be unstable in restricted network environments.
- DeepSeek is optional; skipping it reduces query expansion quality.

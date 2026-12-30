# 0.6.0

本地源码已恢复，增加本地 MCP 与离线图版。历史版本记录仅供追溯。当前用法见 [README](../README.md)。

# Development Log

## 2026-05-09

- Bumped package version to `0.5.9`.
- Added web-side AI configuration:
  - `GET /api/ai/status` reports provider, mode, local fallback, raw-only mode, and a masked key.
  - `POST /api/ai/configure` writes the selected provider/key to `.env` without returning the raw key and preserves Pinterest fields.
  - Frontend topbar now shows `AI 未配置 · 本地扩展` when no API is configured; clicking it opens a compact DeepSeek / Claude / GPT config modal.
- Expanded AI provider support:
  - DeepSeek and GPT/OpenAI use OpenAI-compatible chat completions.
  - Claude uses the Anthropic Messages API shape.
  - Provider failures continue to fall back to local keyword expansion.
  - `DEEPSEEK_SKIP=1` remains the raw-only compatibility switch.
- Updated first-run config, startup logs, `.env.example`, README/config guides, CODEMAP/TASKS/HANDOFF, release notes, and tests.

## 2026-05-09

- Bumped package version to `0.5.8`.
- Fixed configuration-time Pinterest validation false failure:
  - User reported `Pinterest 验证失败：[config] Pinterest auth: cookie loaded via env (pending validation)`.
  - Root cause: `check_pinterest_auth.py --validate --json` kept stdout as JSON but still printed startup diagnostics to stderr.
  - In Windows PowerShell with `$ErrorActionPreference = "Stop"`, native stderr can be surfaced as a `NativeCommandError`, so `configure_env.ps1` entered the validation catch block.
  - JSON mode now suppresses startup diagnostics on both stdout and stderr; non-JSON mode can still show diagnostics.
- Added regression assertion that JSON validation does not emit `[config]` to stderr.
- Verified:
  - `check_pinterest_auth.py --validate --json`: exit `0`, stdout pure JSON, stderr length `0`.
  - `check_pinterest_auth.py --validate --session-value definitely_bad_cookie --json`: exit `2`, stdout pure JSON, stderr length `0`.
  - PowerShell strict-mode capture of the validation command returns `OK`, `raw_count=1`, and does not enter `catch`.

## 2026-05-09

- Bumped package version to `0.5.7`.
- Fixed the next Pinterest dedicated-login blocker from user testing:
  - The helper could read `_pinterest_sess`, then fail candidate validation with `ModuleNotFoundError`.
  - Root cause: `scripts/pinterest_login_helper.py` could be launched with only the `scripts` directory on `sys.path`; unlike `check_pinterest_auth.py`, it did not guarantee the project root was importable before importing `app.adapters.pinterest`.
  - Added project-root insertion to `sys.path` in the helper.
  - Candidate validation now temporarily writes the candidate into `app.config.PINTEREST_SESS` / `PINTEREST_ENABLED`, probes with `PinterestAdapter`, then restores previous values.
  - Sanitized exception details are returned without leaking Cookie values.
- Added regression tests:
  - Candidate validation works when `sys.path` initially only contains `scripts`.
  - The helper can be imported when launched from the `scripts` directory.
- Verified:
  - `python -m pytest tests\test_pinterest_login_helper.py -q`: `14 passed`.
  - `python -m compileall app scripts tests -q`: passed.
  - `python -m pytest -q`: `39 passed`.
  - `scripts\pinterest_login_helper.py --timeout 1`: no `ModuleNotFoundError`; expected timeout with no login in the short smoke run.

## 2026-05-09

- Bumped package version to `0.5.6`.
- Fixed the dedicated Pinterest login helper false-positive reported by the user:
  - A stale `_pinterest_sess` left in `data/browser_profile/pinterest_login` is no longer accepted just because it exists.
  - Candidate cookies from CDP/profile are now live-validated before the helper returns success.
  - Existing valid dedicated-profile auth can still be reused, but invalid auth keeps the helper waiting for a fresh login.
- Updated configuration UX:
  - "Cookie read" is now described as pending validation.
  - Only live `auth_ok` is treated as final success.
  - Validation failure tells the user that the Cookie was saved but Pinterest was not successfully configured.
- Added web reconfiguration path:
  - New `POST /api/pinterest/configure` opens local `configure.bat`.
  - The top-right Pinterest status chip opens configuration when auth is missing/invalid and re-tests when auth is valid.
  - `POST /api/pinterest/test` reloads `.env` before probing so a newly saved Cookie can be picked up without restarting the server.
- Added regression tests for stale profile-cookie handling, candidate-cookie validation, clickable configuration, and runtime `.env` reload.
- Verified:
  - `python -m compileall app scripts tests -q`: passed.
  - `python -m pytest -q`: `38 passed`.
  - `scripts/check_pinterest_auth.py --validate --json`: `auth_ok` with the local valid Cookie.
  - `scripts/check_pinterest_auth.py --validate --session-value definitely_bad_cookie --json`: `auth_failed` without leaking the value.

## 2026-05-09

- Bumped package version to `0.5.5`.
- Fixed dedicated Pinterest login helper detection after user reported repeated `WebSocketBadStatusException` despite being logged in:
  - Suppressed WebSocket `Origin` header for DevTools local CDP connections.
  - Added `--remote-debugging-address=127.0.0.1`.
  - Added `--remote-allow-origins=http://127.0.0.1:{port},http://localhost:{port}`.
  - Added fallback extraction from isolated profile cookie DB:
    - `data/browser_profile/pinterest_login/Default/Network/Cookies`
    - `data/browser_profile/pinterest_login/Local State`
  - Verified against the user's already logged-in dedicated profile: `_pinterest_sess` was found without printing the value.
- Added tests for CDP origin handling and profile-cookie fallback.
- Verified:
  - `python -m compileall scripts tests -q`: passed.
  - `python -m pytest -q`: `32 passed`.

## 2026-05-09

- Bumped package version to `0.5.4`.
- Reworked Pinterest auth/runtime diagnostics:
  - Added `app/runtime_status.py` for sanitized Pinterest/source status.
  - Updated `app/adapters/pinterest.py` to probe auth and classify failures.
  - Updated `app/services.py` to skip Pinterest when unavailable and keep Local/optional sources available.
  - Added `/api/source-status`, `/api/pinterest/status`, and `/api/pinterest/test`.
  - Updated startup status output and frontend source diagnostics.
- Updated user docs and config template:
  - `README.md`, `CONFIG_GUIDE.md`, `docs/CONFIG_GUIDE.md`, `.env.example`.
- Added `.gitignore` for local/private state.
- Verified:
  - `python -m compileall app scripts tests -q`: passed.
  - `python -m pytest -q`: `28 passed`.

## 2026-05-08

- Follow-up UX fix for dedicated Pinterest login helper:
  - Added visible progress prompts in `scripts/pinterest_login_helper.py`:
    - startup banner
    - browser/profile/port lines
    - connection status
    - polling progress lines (`[检测 x/y] ...`)
  - Separated channels to keep machine output stable:
    - progress logs now go to `stderr`
    - JSON result remains on `stdout`
  - Updated `scripts/configure_env.ps1` helper invocation to stop merging `2>&1`, preventing JSON parse failures when progress logs are present.
- Updated tests:
  - `tests/test_pinterest_login_helper.py` now verifies helper progress logs are emitted.
  - `tests/test_release_packaging.py` now enforces helper invocation without `2>&1`.
- Verified:
  - `python -m pytest -q`: `25 passed`.
  - `python -m compileall app scripts tests -q`: passed.
  - PowerShell parse: `configure_env.ps1 syntax OK`.

- Bumped package version to `0.5.3`.
- Added Pinterest dedicated login helper:
  - New file `scripts/pinterest_login_helper.py`.
  - Uses isolated profile: `data/browser_profile/pinterest_login`.
  - Launches Edge/Chrome with remote debugging and reads `_pinterest_sess` via DevTools Protocol.
  - Avoids reading user primary Chrome profile.
- Added dependency: `websocket-client>=1.8` in `requirements.txt`.
- Updated configuration fallback flow (`scripts/configure_env.ps1`):
  - Keeps system browser scan as quick attempt.
  - On failure offers Pinterest dedicated login helper, manual paste, or skip.
  - Dedicated helper result can directly populate `.env`.
- Updated runtime recommendation text in `app/config.py` to mention dedicated login helper path.
- Updated release packaging exclusions:
  - `scripts/make_release_zip.ps1` now explicitly excludes `data/browser_profile`.
- Added tests:
  - New `tests/test_pinterest_login_helper.py`.
  - Updated `tests/test_release_packaging.py`.
- Verified `python -m pytest tests\test_pinterest_login_helper.py tests\test_release_packaging.py -q`: `16 passed`.
- Verified `python -m pytest -q`: `24 passed`.
- Verified `python -m compileall app scripts tests -q`: passed.
- Verified PowerShell parse: `[scriptblock]::Create((Get-Content scripts\configure_env.ps1 -Raw)) | Out-Null`.
- Built `dist/reference_board_finder_v0.5.3_windows_20260508.zip`.
- Inspected ZIP:
  - Included: `scripts/pinterest_login_helper.py`, `scripts/check_pinterest_auth.py`, `app/pinterest_auth.py`.
  - Excluded: `.env`, `.venv`, `data/refboard.db`, `data/images/*`, `data/exports/*`, `data/browser_profile/*`.

- Bumped package version to `0.5.2`.
- Added `app/pinterest_auth.py` as a shared Pinterest cookie detection module.
  - Browser order: `edge -> chrome -> firefox -> brave -> chromium`.
  - Structured result: `session/source/authenticated/attempts`.
  - Each attempt now includes `browser/label/ok/error`.
- Updated `app/config.py`:
  - Removed duplicate browser-cookie detection implementation.
  - Reused `detect_pinterest_session()` while keeping `PINTEREST_AUTH_*` and `get_runtime_status()` contract stable.
  - Startup recommendation now mentions Chrome explicitly.
- Added `scripts/check_pinterest_auth.py`:
  - `--json` output without exposing cookie value.
  - Exit code `0` authenticated, `2` unauthenticated, `1` script error.
- Updated `configure.bat`:
  - Creates `.venv` when missing.
  - Installs `requirements.txt`.
  - Calls `scripts/configure_env.ps1` with `.venv\Scripts\python.exe`.
- Reworked Pinterest flow in `scripts/configure_env.ps1`:
  - Automatic detection at configuration time with per-browser output.
  - Existing manual cookie mode now supports keep / redetect / repaste / clear.
  - Failed detection offers retry detection, manual paste, or skip.
  - Success path can save detected session into `.env`.
- Updated docs and templates for new configuration behavior and Chrome caveat:
  - `.env.example`, `README_START_HERE.md`, `CONFIG_GUIDE.md`, `docs/CONFIG_GUIDE.md`, `RELEASE_NOTES.md`, `CODEMAP.md`, `TASKS.md`, `HANDOFF.md`.
- Added/updated tests:
  - New `tests/test_pinterest_auth.py`.
  - Updated `tests/test_release_packaging.py` for new script presence and config-flow contract.
- Verified `python -m pytest -q`: `19 passed`.
- Verified `python -m compileall app tests scripts -q`: passed.
- Verified PowerShell parse: `[scriptblock]::Create((Get-Content scripts\configure_env.ps1 -Raw)) | Out-Null`.
- Verified `python scripts/check_pinterest_auth.py --json` returns sanitized JSON and uses exit code contract (`2` when unauthenticated).
- Built `dist/reference_board_finder_v0.5.2_windows_20260508.zip`.
- Inspected ZIP:
  - Included: `scripts/check_pinterest_auth.py`, `app/pinterest_auth.py`, `configure.bat`, `VERSION`.
  - `VERSION` inside ZIP is `0.5.2`.
  - Excluded: `.env`, `.venv`, `data/refboard.db`, and files under `data/images` / `data/exports`.

- Bumped package version to `0.5.1`.
- Fixed startup port collision handling:
  - `start.bat` now scans `127.0.0.1:8000-8020` and uses the first available port.
  - If `8000` is busy, the startup window prints the selected fallback port and the browser opens that address.
  - If all ports in the range are busy, startup fails with a clear range-level error.
- Updated `run.py` to read optional `HOST` and `PORT` environment variables for development startup.
- Updated user-facing startup docs: `0_先看这里.txt`, `README_START_HERE.md`, `README.md`, and `RELEASE_NOTES.md`.
- Added release packaging contract tests for auto-port startup behavior and `run.py` environment overrides.
- Verified `python -m pytest tests/test_release_packaging.py -q`: `10 passed`.
- Verified direct port scanner command returned an available fallback port while `8000` was occupied.
- Verified batch `for /f` port selection command returned `8001` in the current environment.
- Verified `python -m pytest -q`: `16 passed`.
- Verified `python -m compileall app tests -q`: passed.
- Built `dist/reference_board_finder_v0.5.1_windows_20260508.zip`.
- Inspected ZIP:
  - Included: `VERSION`, `start.bat`, `run.py`, `0_先看这里.txt`, `README_START_HERE.md`, `CHANGELOG.md`, `RELEASE_NOTES.md`.
  - `VERSION` inside ZIP is `0.5.1`.
  - `start.bat` inside ZIP contains the auto-port markers.
  - Excluded: `.env`, `.venv`, `data/refboard.db`, and files under `data/images` / `data/exports`.

## 2026-05-08

- Bumped package version to `0.5.0`.
- Root cause cluster addressed:
  - No DeepSeek key path had weak fallback expansion for short prompts.
  - Pinterest authentication success/failure was not visible enough to users.
- Implemented local expansion upgrade:
  - Updated `app/parser.py` with `collect_seed_terms(...)` to combine lexicon hits and normalized English tokens.
  - Updated `app/llm.py::_fallback_expand(...)` to generate richer context + visual-modifier combinations for short prompts (for example `赛博朋克`).
  - Preserved explicit raw-only behavior when `DEEPSEEK_SKIP=1`.
- Implemented Pinterest auth diagnostics:
  - Updated `app/config.py` browser probing order to `edge -> firefox -> chrome -> brave -> chromium`.
  - Added structured status fields and sanitized runtime status payload via `get_runtime_status()`.
  - Added startup diagnostics logs with per-browser attempts and recommendation text.
  - Added `GET /api/status` in `app/api/routes.py`.
- Implemented low-result diagnosis UX:
  - Added `query_count` and `queries` to `run_search()` return payload in `app/services.py`.
  - Added topbar Pinterest status chip + tooltip diagnostics in `app/static/index.html`.
  - Added low-result toast warnings for unauthenticated Pinterest and single-query searches.
- Updated configuration UX/docs:
  - Updated `scripts/configure_env.ps1` wording and compatibility warning for old raw-only mode (`DEEPSEEK_SKIP=1`), including “搜索结果很少” guidance.
  - Updated `CONFIG_GUIDE.md` + `docs/CONFIG_GUIDE.md` + `README_START_HERE.md`.
- Added/updated tests:
  - `tests/test_llm_config.py`: local expansion count/assertions + explicit raw-only assertion.
  - `tests/test_status_config.py`: runtime status contract and route-source existence check.
  - `tests/test_release_packaging.py`: config script wording check for low-result warning.
- Verified `python -m pytest -q`: `14 passed`.
- Verified `python -m compileall app tests -q`: passed.
- Verified PowerShell parse: `configure_env.ps1 syntax OK`.
- Verified local fallback behavior:
  - `llm.DEEPSEEK_SKIP=False`, `llm.DEEPSEEK_API_KEY=""`
  - `expand_queries("赛博朋克", n=10)` returned `10` queries, including `cyberpunk city/street/night/neon` variants.
- Verified runtime status endpoint via local startup smoke:
  - `GET /api/status` returned `pinterest.{authenticated,source,message,attempts}` and `deepseek.{enabled,local_fallback,raw_only}`.
  - `GET /` returned UI HTML successfully.
- Verified search diagnostics payload via local startup smoke:
  - `POST /api/search` response now contains `added`, `queries`, `query_count`, `round`, `search_id`.
- Built `dist/reference_board_finder_v0.5.0_windows_20260508.zip`.
- Inspected ZIP:
  - Included: `scripts/configure_env.ps1`, `.env.example`, `VERSION`.
  - `VERSION` inside ZIP is `0.5.0`.
  - Excluded: `.env`, `.venv`, `data/refboard.db`, and files under `data/images` / `data/exports`.

## 2026-05-08

- Bumped package version to `0.4.2`.
- Root cause: first-run `scripts/configure_env.ps1` forced users without API key into a skip/raw-only branch, so searches often used only one query.
- Fix strategy: keep `DEEPSEEK_SKIP` contract unchanged, but change the wizard default to `DEEPSEEK_SKIP=0` so no-key users use local keyword expansion fallback.
- Updated `scripts/configure_env.ps1`:
  - New options: `Enter=无 API 也继续本地扩展 / K=填写 Key / R=只用原始输入`.
  - Only explicit `R` writes `DEEPSEEK_SKIP=1`.
  - Updated generated `.env` Chinese comments to explain local fallback behavior.
- Updated `.env.example` comments to clarify:
  - `DEEPSEEK_SKIP=0`: 有 API 用 DeepSeek，无 API 用本地扩展。
  - `DEEPSEEK_SKIP=1`: 只用原始输入（结果通常更少）。
- Updated user docs: `CONFIG_GUIDE.md` + `docs/CONFIG_GUIDE.md`, and `README_START_HERE.md`.
- Updated release records: `CHANGELOG.md`, `RELEASE_NOTES.md`, `HANDOFF.md`.
- Added packaging contract test: `test_configure_script_defaults_no_api_to_local_expansion`.
- Verified `python -m pytest tests/test_release_packaging.py -q`: `8 passed`.
- Verified `python -m pytest -q`: `10 passed`.
- Verified `python -m compileall app tests -q`: passed.
- Verified local fallback behavior with inline script:
  - `llm.DEEPSEEK_SKIP=False`, `llm.DEEPSEEK_API_KEY=""`
  - `expand_queries("modern city street", n=10)` returned `6` queries.
- Built `dist/reference_board_finder_v0.4.2_windows_20260508.zip`.
- Inspected ZIP:
  - Included: `scripts/configure_env.ps1`, `.env.example`, `VERSION`.
  - `VERSION` inside ZIP is `0.4.2`.
  - Excluded: `.env`, `.venv`, `data/refboard.db`, and cached/history files under `data/images` and `data/exports`.

## 2026-05-08

- Bumped package version to `0.4.1`.
- Updated `scripts/configure_env.ps1` so the first-run configuration wizard uses Chinese guidance.
- Updated generated `.env` content to include Chinese comments for `DEEPSEEK_SKIP`, `DEEPSEEK_API_KEY`, `DEEPSEEK_MODEL`, and `PINTEREST_SESS`.
- Updated `.env.example` with Chinese explanatory comments.
- Added release packaging test coverage for the Chinese configuration comments.
- Verified `python -m pytest -q`: 9 passed.
- Verified `python -m compileall app tests -q`: passed.
- Verified `scripts/configure_env.ps1` parses as a PowerShell scriptblock.
- Built `dist/reference_board_finder_v0.4.1_windows_20260508.zip`.
- Inspected ZIP contents: required files present, private/local state absent, and Chinese configuration comments included.

## 2026-05-08

- Established the release-management direction for versioned Windows ZIP packages.
- Added `VERSION` with initial release version `0.4.0`.
- Added `CHANGELOG.md` for version-level history.
- Added `RELEASE_NOTES.md` for users receiving a ZIP package.
- Kept `0_先看这里.txt`, `1_首次配置.bat`, and `2_启动工具.bat` as user-facing entry files.
- Preserved AI collaboration docs separately: `README.md`, `AGENTS.md`, `CODEMAP.md`, `TASKS.md`, and `HANDOFF.md`.
- Planned release package exclusions for private state and local artifacts: `.env`, `.venv`, `.claude`, `.pytest_cache`, `.playwright-cli`, `output`, `data/refboard.db`, cached images, and historical exports.
- Updated `scripts/make_release_zip.ps1` to read `VERSION` and emit `reference_board_finder_v0.4.0_windows_20260508.zip`.
- Restored root-level user docs `README_START_HERE.md` and `CONFIG_GUIDE.md` for the numbered user entry files.
- Verified `python -m pytest -q`: 8 passed.
- Verified `python -m compileall app tests -q`: passed.
- Built `dist/reference_board_finder_v0.4.0_windows_20260508.zip`.
- Inspected ZIP contents: required user, release, AI, app, script, and docs files present; private/local state absent; `data/images/` and `data/exports/` empty.

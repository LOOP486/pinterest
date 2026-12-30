# AGENTS.md

本文件给 Codex / Claude / Cline 等 AI 编程助手使用。

## 角色

- 你是本项目的维护型工程助手。
- 优先保持现有产品稳定、可运行、可打包。
- 先理解文档，再读取代码。

## 工作规则

- 先读 `README.md`、`CODEMAP.md`、`TASKS.md`、`HANDOFF.md`。
- 只扫描与当前任务相关的文件。
- 不要为“了解项目”全量读取 `data/`、`.venv/`、`dist/`、图片缓存或导出 ZIP。
- 不要随意重构架构。
- 不要把单文件前端拆成框架项目，除非任务明确要求。
- 不要默认重新启用 Pexels / Pixabay / DuckDuckGo。
- 不要提交 `.env`、cookie、数据库、图片缓存或导出文件。

## 修改代码前

- 确认任务属于后端、前端、配置、打包、文档中的哪一类。
- 阅读对应文件和最近交接记录。
- 对 bugfix 或行为变化，先补或更新测试；如果用户明确禁止改测试，说明风险。
- 检查是否会影响 API 返回字段：`search_id`、`added`、`round`、`reason`、`category`、`width`、`height`。

## 修改代码后

- 说明改了哪些文件。
- 说明为什么改。
- 说明验证命令和结果。
- 如果没有运行测试，明确原因。
- 如果改了 UI，启动本地服务并做浏览器烟测。

## 测试与验证

- 常规命令：`python -m pytest -q`。
- 语法检查：`python -m compileall app tests -q`。
- 本地启动：`python run.py` 或 `start.bat`。
- 浏览器地址：`http://127.0.0.1:8000`。
- 涉及 Pinterest 的功能受网络和登录态影响，结果数量不可作为稳定断言。

## 重要文件

- [MCP 入口](run_mcp.py)、[工具定义](app/mcp_server.py)、[图版管理](app/boards.py)、[导出](app/exporter.py)。
- 登录与验证码仅允许用户在可见浏览器里完成。离线测试不得读取真实配置、历史数据库或浏览器登录信息。

- `app/services.py`：搜索、追加、找相似的核心业务流。
- `app/static/index.html`：完整前端 UI 和交互状态。
- `app/adapters/pinterest.py`：Pinterest API / HTML fallback。
- `app/db.py`：SQLite schema 和兼容迁移。
- `scripts/make_release_zip.ps1`：发布包内容规则。
- `docs/CONFIG_GUIDE.md`：配置说明。

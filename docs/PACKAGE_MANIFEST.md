# Package Manifest

本项目的发布包是 Windows 源码工具包，不内置 Python，不打包 exe。目标是让别人解压后通过 `configure.bat` 和 `start.bat` 直接使用。

## 发布 ZIP 应包含

- [run_mcp.py](../run_mcp.py) 启动本地 MCP，离线模板随 app 一起打包。
- [requirements-dev.txt](../requirements-dev.txt) 与 tests 供离线测试使用。

- `app/`：后端、前端和图片检索逻辑。
- `scripts/`：配置和打包用的 PowerShell 辅助脚本。
- `docs/`：配置、发布、工具背景和旧文档归档。
- `requirements.txt`：Python 依赖列表。
- `run.py`：开发启动入口。
- `0_先看这里.txt`：解压后第一眼引导。
- `1_首次配置.bat`：普通用户配置入口，内部调用 `configure.bat`。
- `2_启动工具.bat`：普通用户启动入口，内部调用 `start.bat`。
- `configure.bat`：首次配置入口。
- `start.bat`：普通用户启动入口。
- `make_release_zip.bat`：生成干净发布包的入口。
- `.env.example`：公开配置模板。
- `VERSION`：当前发布版本号。
- `CHANGELOG.md`：版本级更新记录。
- `RELEASE_NOTES.md`：发给使用者的本版说明。
- `README_START_HERE.md`：普通用户快速使用说明。
- `CONFIG_GUIDE.md`：DeepSeek 和 Pinterest 配置说明。
- `README.md`：项目总入口。
- `AGENTS.md`：AI 协作规则。
- `CODEMAP.md`：代码地图。
- `TASKS.md`：开发任务池。
- `HANDOFF.md`：AI 交接摘要。
- 空的 `data/images/`、`data/library/`、`data/exports/` 目录。

## 发布 ZIP 不应包含

- `.env`：可能包含 DeepSeek API Key 和 Pinterest cookie。
- `.venv/`：本机虚拟环境。
- `.claude/`、`.pytest_cache/`、`.playwright-cli/`：本机工具状态。
- `__pycache__/`：Python 缓存文件。
- `data/refboard.db`：本机历史搜索数据库。
- `data/images/` 里的图片缓存。
- `data/exports/` 里的历史导出 ZIP。
- `dist/_release_stage/`：临时打包目录。
- `output/`：本机验证截图或临时输出。

## 数据策略

发布包默认不带历史数据，避免体积膨胀、项目内容泄露和账号 cookie 泄露。DeepSeek 是否启用由每台电脑自己的 `.env` 决定；`DEEPSEEK_SKIP=1` 时直接使用原始关键词搜索。

## 生成发布包

```text
make_release_zip.bat
```

生成路径：

```text
dist/reference_board_finder_vX.Y.Z_windows_YYYYMMDD.zip
```

生成后建议解压到新目录，运行 `configure.bat` 和 `start.bat` 做一次冒烟测试。

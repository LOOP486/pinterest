# 代码地图

先看 [README](README.md) 了解两个入口。一次检索就是一张图版，数据库沿用原来的 searches 表。画板编号、search_id 和 board_id 指向同一行。

| 想改什么 | 打开哪里 |
| --- | --- |
| 网页与按钮 | [start.bat](start.bat) 选择端口，[run.py](run.py) 供开发使用。[app/main.py](app/main.py) 启动 FastAPI。[网页](app/static/index.html) 经 [路由](app/api/routes.py) 操作数据。 |
| AI 工具 | [run_mcp.py](run_mcp.py) 固定工作目录并以 stdio 启动。[app/mcp_server.py](app/mcp_server.py) 定义七个工具及公开的返回字段。 |
| 分组、选图、理由 | [app/boards.py](app/boards.py) 把多组关键词依次交给共用检索，限制导入范围，核对每张图片的归属。网页也走这里修改收藏和丢弃状态。 |
| 搜索和去重 | [app/services.py](app/services.py) 中 search_queries 调用适配器，save_images 去重、缓存、入库。网页 run_search 先扩词，run_similar 使用新增收藏查找相似。 |
| 图源 | [Pinterest](app/adapters/pinterest.py) 检查登录和验证响应，受限时停止同批查询。[Local](app/adapters/local.py) 按相对路径检索，检查图片能否解码。可选图源默认关闭。 |
| 网页扩词 | [app/llm.py](app/llm.py) 调用配置的服务商，未配置或失败时使用 [本地规则](app/parser.py)。MCP 的分组搜索不走这一步。 |
| 账号与设置 | [configure.bat](configure.bat) 运行[配置向导](scripts/configure_env.ps1)。[登录助手](scripts/pinterest_login_helper.py) 只用于人工配置。[app/config.py](app/config.py) 在启动或明确刷新时加载设置，[app/runtime_status.py](app/runtime_status.py) 保存进程内状态。 |
| 本地数据 | [app/db.py](app/db.py) 初始化 SQLite，已有图片表补 reason 字段。缓存、导入库、网页 ZIP 分别位于 data 下的 images、library、exports。 |
| 导出 | [app/exporter.py](app/exporter.py) 先检查选中的所有文件，然后写 ZIP 或离线目录。[app/board.html](app/board.html) 是单文件页面模板。 |
| 验证 | [工作台与图版](tests/test_board.py)、[真实协议](tests/test_stdio.py)、[浏览器离线交互](tests/browser_smoke.py)。 |

历史分类器 [classifier.py](app/classifier.py) 保留用于兼容。当前 MCP 分类取自调用方提供的设计维度，程序不会自己判断图像内容。

# 配置指南

本工具的运行配置集中在项目根目录 `.env`，核心包括 AI 关键词扩展和 Pinterest 登录态。

## 本机配置

公开字段见 [.env.example](.env.example)。运行配置向导后保留本机生成的 .env。环境变量优先于文件。MCP 接入和 RBF_OUTPUT_ROOT 设置见 [使用说明](README.md)。

- 不填 AI API Key 仍可用本地关键词扩展，网页端会显示 `AI 未配置 · 本地扩展`
- `AI_PROVIDER` 可选 `deepseek` / `claude` / `openai`
- 网页端可直接点击 AI 状态配置 DeepSeek / Claude / GPT，使用者只需要输入 API 密钥
- `DEEPSEEK_SKIP=1` 是兼容保留的高级开关，会完全跳过 AI 和本地词典扩展，只用原始输入
- 不填 `PINTEREST_SESS` 不会导致程序崩溃，Pinterest 会被自动跳过
- Local 图源默认开启（`data/library`）

## AI 配置方式

推荐使用网页端：

1. 启动工具并打开网页
2. 点击右上角 `AI` 状态，或关键词栏左侧 `Local Keywords`
3. 选择 `DeepSeek` / `Claude` / `GPT`
4. 粘贴对应 API Key
5. 点击保存

也可以运行 `configure.bat`，在首次配置向导中选择 `D=DeepSeek`、`C=Claude`、`G=GPT`。保存后 `.env` 会保留 Pinterest 字段，不会覆盖掉已有 Cookie。

## AI 状态说明

- `local_fallback`：AI 未配置，当前使用本地关键词扩展
- `api_configured`：已配置 API Key，当前使用所选 Provider 扩展关键词
- `raw_only`：`DEEPSEEK_SKIP=1`，只使用原始输入

接口：

- `GET /api/ai/status`
- `POST /api/ai/configure`
- `GET /api/status`

安全规则：接口只返回掩码后的 Key；控制台和日志不打印完整 API Key。

## Pinterest 配置优先路径

1. 运行 configure.bat，在 Pinterest 步骤输入 L。
2. 在可见的 Edge 或 Chrome 专用登录窗口亲自登录并完成验证。也可选择检测已经登录的系统浏览器。
3. 向导在本机保存并验证。验证失败后由用户重新打开配置，禁止通过自动重试规避验证。

注意：读取到 `_pinterest_sess` 只代表浏览器里存在 Cookie，不代表 Pinterest 已接受该登录态。只有联网验证返回 `auth_ok` 才算配置成功。如果专用登录窗口里残留了旧 Cookie，工具会先验证它；验证失败时会继续等待你重新登录，不再提前报成功。

手动验证命令：

```text
.\.venv\Scripts\python.exe scripts/check_pinterest_auth.py --validate --json
```

## Pinterest 状态码

- `env_missing`：没有 `.env`
- `cookie_missing`：没有 `PINTEREST_SESS`
- `cookie_loaded`：Cookie 已读取，待验证
- `auth_ok`：登录态有效
- `auth_failed`：登录态无效
- `cookie_expired`：Cookie 可能过期
- `network_error`：网络失败
- `parser_error`：返回结构变化
- `rate_limited`：请求被限流
- `disabled`：Pinterest 被禁用

## 运行时诊断接口

- `GET /api/status`
- `GET /api/source-status`
- `GET /api/pinterest/status`
- `POST /api/pinterest/test`
- `POST /api/pinterest/configure`

网页右上角 Pinterest 状态 chip 可以点击：未配置或登录失效时会打开本地配置窗口；已登录时会重新检测 `.env` 中的 Cookie。

## 安全

- 不要提交 `.env`
- 不要提交 `data/browser_profile`
- 不要在日志中暴露完整 Cookie 或完整 API Key
- `.env.example` 只能放占位符

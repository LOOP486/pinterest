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

1. 运行 configure.bat，在 Pinterest 步骤按 Enter。向导优先检测 Chrome 或系统默认浏览器，再尝试其他支持的浏览器。检测到登录信息后联网验证，只有返回 `auth_ok` 才会把自动检测的结果保存到本机 .env。输入 S 可以跳过并保留已有配置。
2. 提示文件被占用时，完全退出 Chrome 后按 Enter 重试。如果提示受加密保护，可能是 [Windows 上的应用绑定加密](https://security.googleblog.com/2024/07/improving-security-of-chrome-cookies-on.html)。关闭 Chrome 无法解除加密。无需提权或关闭安全功能。
3. 在 Pinterest 步骤也可直接输入 L 打开专用登录窗口，跳过日常浏览器检测。优先使用 Chrome，找不到时使用 Edge。在可见窗口亲自登录并完成验证，保持窗口打开。日常浏览器会锁定正在使用的资料，[Chrome 136 起也不允许调试默认资料目录](https://developer.chrome.com/blog/remote-debugging-port)。专用窗口使用独立资料，首次可能需要重新登录。

读取到 `_pinterest_sess` 只代表浏览器里存在 Cookie。只有联网验证返回 `auth_ok`，才能确认 Pinterest 接受了这次登录。保存成功后，直接运行 2_启动工具.bat 即可。登录过期、主动退出或平台要求重新验证时，才需要再次登录。

联网超时请检查代理或网络。验证和搜索使用 HTTPX，优先沿用 HTTPS_PROXY 或 ALL_PROXY，遵守 NO_PROXY。Windows 可使用已启用的系统手动代理。仅设置 PAC 脚本时无法保证自动继承。专用窗口的本机通信直接走回环地址。如果提示本机窗口断开，请重新打开专用窗口并保持打开。

只检查 Chrome 默认资料是否被占用，可运行 `.\.venv\Scripts\python.exe scripts/check_pinterest_auth.py --chrome-status --json`。此检查不读取文件内容，`available` 仅表示可打开文件，不能证明登录有效。

手动验证命令：

```text
.\.venv\Scripts\python.exe scripts/check_pinterest_auth.py --validate --json
```

## Pinterest 状态码

- `env_missing`：没有 `.env`
- `cookie_missing`：没有 `PINTEREST_SESS`
- `cookie_loaded`：Cookie 已读取，待验证
- `auth_ok`：登录态有效
- `unauthenticated` 表示尚未登录。专用窗口会继续等待本人完成登录。
- `auth_failed` 表示访问被拒绝或需要检查登录与验证。
- `endpoint_changed` 表示接口返回 404，路径可能已变化，重复登录无法确认原因。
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

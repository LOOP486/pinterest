# Reference Board Finder - Windows 使用说明

这是一个给城市/建筑设计师用的本地参考图工作台。输入中文或英文设计描述后，工具会用 DeepSeek 扩展英文检索关键词，再从 Pinterest 抓取参考图；你可以收藏、继续找相似，并导出 ZIP。

## 解压后先点哪个

为了让第一次使用更直观，发布包根目录里有 3 个编号文件：

```text
0_先看这里.txt
1_首次配置.bat
2_启动工具.bat
```

第一次使用时，先打开 `0_先看这里.txt`，然后双击 `1_首次配置.bat`。以后日常使用只需要双击 `2_启动工具.bat`。

`configure.bat` 和 `start.bat` 是同一套入口的英文/开发命名版本，编号入口只是为了让普通使用者更容易看懂。

## 1. 安装 Python

如果电脑还没有 Python，请从官网安装：

```text
https://www.python.org/downloads/
```

安装时请勾选：

```text
Add python.exe to PATH
```

建议使用 Python 3.10 或更新版本。

## 2. 首次配置

双击运行：

```text
1_首次配置.bat
```

配置向导会要求输入：

- `DEEPSEEK_API_KEY`：可选，用于把你的设计描述扩展成更好的图片搜索词。选择跳过后，工具会直接用你输入的原始关键词搜索。
- `DEEPSEEK_MODEL`：默认 `deepseek-chat`，通常直接按 Enter。
- `PINTEREST_SESS`：可选。默认留空即可。

Pinterest 推荐配置方式：

1. 用 Edge 或 Firefox 打开 Pinterest。
2. 登录你的 Pinterest 账号。
3. 回到本工具，运行 `start.bat`。

工具启动时会尝试自动读取浏览器里的 Pinterest 登录信息。只有自动读取失败时，才需要按 `CONFIG_GUIDE.md` 手动填写 `PINTEREST_SESS`。

## 3. 启动工具

双击运行：

```text
2_启动工具.bat
```

第一次启动会自动创建 `.venv` 并安装依赖。等待完成后，浏览器会打开：

```text
http://127.0.0.1:8000
```

使用时保持 `start.bat` 的窗口打开。关闭这个窗口，服务也会停止。

## 常见问题

### 提示找不到 Python

请重新安装 Python，并确认安装时勾选了 `Add python.exe to PATH`。安装后重新打开 `configure.bat` 或 `start.bat`。

### 提示 8000 端口被占用

通常是已经开着一个 Reference Board Finder。关掉旧窗口后再运行 `start.bat`。

### Pinterest 图片质量不稳定

先确认你已经用 Edge 或 Firefox 登录 Pinterest。Chrome 在部分 Windows 环境下不一定能被自动读取登录 cookie，所以优先推荐 Edge 或 Firefox。

### DeepSeek 跳过会怎样

工具仍能启动，并且不会再启用 DeepSeek 或本地词典扩展；搜索会直接使用你输入的原始关键词。想恢复 AI 扩展时，重新运行 `configure.bat` 并填写 `DEEPSEEK_API_KEY`。

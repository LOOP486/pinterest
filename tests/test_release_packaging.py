import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


class ReleasePackagingContractTest(unittest.TestCase):
    def read(self, relative_path: str) -> str:
        return (ROOT / relative_path).read_text(encoding="utf-8")

    def test_public_distribution_files_exist(self):
        required = [
            "0_先看这里.txt",
            "1_首次配置.bat",
            "2_启动工具.bat",
            "README_START_HERE.md",
            "CONFIG_GUIDE.md",
            "configure.bat",
            "make_release_zip.bat",
            ".env.example",
            ".gitignore",
            "VERSION",
            "run_mcp.py",
            "CHANGELOG.md",
            "RELEASE_NOTES.md",
            "README.md",
            "AGENTS.md",
            "CODEMAP.md",
            "TASKS.md",
            "HANDOFF.md",
            "docs/DEV_LOG.md",
            "docs/PACKAGE_MANIFEST.md",
            "docs/TOOL_REFERENCE.md",
            "scripts/configure_env.ps1",
            "scripts/check_pinterest_auth.py",
            "scripts/pinterest_login_helper.py",
            "scripts/make_release_zip.ps1",
        ]
        missing = [path for path in required if not (ROOT / path).exists()]
        self.assertEqual([], missing)

    def test_numbered_root_entries_make_first_run_obvious(self):
        quickstart = self.read("0_先看这里.txt")
        first = self.read("1_首次配置.bat")
        second = self.read("2_启动工具.bat")
        self.assertIn("第一步", quickstart)
        self.assertIn("1_首次配置.bat", quickstart)
        self.assertIn("第二步", quickstart)
        self.assertIn("2_启动工具.bat", quickstart)
        self.assertIn("configure.bat", first)
        self.assertIn("start.bat", second)

    def test_env_example_has_only_expected_blank_public_keys(self):
        env_example = self.read(".env.example")
        self.assertIn("AI_PROVIDER=deepseek", env_example)
        self.assertIn("DEEPSEEK_API_KEY=", env_example)
        self.assertIn("DEEPSEEK_MODEL=deepseek-chat", env_example)
        self.assertIn("CLAUDE_API_KEY=", env_example)
        self.assertIn("CLAUDE_MODEL=", env_example)
        self.assertIn("OPENAI_API_KEY=", env_example)
        self.assertIn("OPENAI_MODEL=", env_example)
        self.assertIn("DEEPSEEK_SKIP=0", env_example)
        self.assertIn("PINTEREST_SESS=", env_example)
        self.assertNotIn("sk-", env_example)
        self.assertNotIn("_pinterest_sess=", env_example)

    def test_start_script_guides_first_run_and_checks_port(self):
        start = self.read("start.bat")
        self.assertIn("configure.bat", start)
        self.assertIn(".env", start)
        self.assertIn("DeepSeek", start)
        self.assertIn("AI:", start)
        self.assertIn("Pinterest", start)
        self.assertIn("127.0.0.1", start)
        self.assertIn("8000", start)
        self.assertIn("TcpListener", start)

    def test_configure_bat_bootstraps_venv_and_dependencies(self):
        script = self.read("configure.bat")
        self.assertIn(".venv", script)
        self.assertIn("requirements.txt", script)
        self.assertIn("configure_env.ps1", script)
        self.assertIn(".venv\\Scripts\\python.exe", script)

    def test_start_script_auto_selects_next_free_port(self):
        start = self.read("start.bat")
        self.assertIn("PORT_START=8000", start)
        self.assertIn("PORT_END=8020", start)
        self.assertIn("FirstFreePort", start)
        self.assertIn("Port %PORT_START% is busy", start)
        self.assertIn("Selected port: %PORT%", start)
        self.assertIn("--port %PORT%", start)
        self.assertNotIn("change the port in start.bat", start)

    def test_run_py_accepts_host_and_port_from_environment(self):
        run_py = self.read("run.py")
        self.assertIn("import os", run_py)
        self.assertIn("os.getenv(\"HOST\", \"127.0.0.1\")", run_py)
        self.assertIn("os.getenv(\"PORT\", \"8000\")", run_py)
        self.assertIn("port=port", run_py)

    def test_release_script_uses_clean_allowlist_and_excludes_private_state(self):
        script = self.read("scripts/make_release_zip.ps1")
        for expected in [
            "$Version",
            "VERSION",
            "run_mcp.py",
            "reference_board_finder_v",
            "_windows_",
            "Compress-Archive",
            "app",
            "scripts",
            "data",
            "images",
            "library",
            "exports",
        ]:
            self.assertIn(expected, script)
        for forbidden in [
            ".env",
            ".venv",
            ".claude",
            ".pytest_cache",
            ".playwright-cli",
            "output",
            "__pycache__",
            "refboard.db",
            "data/browser_profile",
        ]:
            self.assertIn(forbidden, script)

    def test_docs_explain_setup_and_data_policy(self):
        version = self.read("VERSION").strip()
        readme = self.read("README_START_HERE.md")
        config = self.read("CONFIG_GUIDE.md")
        manifest = self.read("docs/PACKAGE_MANIFEST.md")
        changelog = self.read("CHANGELOG.md")
        release_notes = self.read("RELEASE_NOTES.md")
        dev_log = self.read("docs/DEV_LOG.md")
        self.assertIn("configure.bat", readme)
        self.assertIn("start.bat", readme)
        self.assertIn("DeepSeek", config)
        self.assertIn("Claude", config)
        self.assertIn("GPT", config)
        self.assertIn("AI_PROVIDER", config)
        self.assertIn("网页端", config)
        self.assertIn("DEEPSEEK_SKIP", config)
        self.assertIn("PINTEREST_SESS", config)
        self.assertIn("Chrome", config)
        self.assertIn("专用登录窗口", config)
        self.assertIn("读取到 `_pinterest_sess` 只代表浏览器里存在 Cookie", config)
        self.assertIn("右上角 Pinterest 状态 chip 可以点击", config)
        self.assertIn(".env", manifest)
        self.assertIn(".venv", manifest)
        self.assertIn("data/images", manifest)
        self.assertIn("data/exports", manifest)
        self.assertIn(version, changelog)
        self.assertIn("1_首次配置.bat", release_notes)
        self.assertIn("2_启动工具.bat", release_notes)
        self.assertIn("2026-05-08", dev_log)
        app_config = self.read("app/config.py")
        self.assertIn("get_runtime_status", app_config)
        requirements = self.read("requirements.txt")
        self.assertIn("websocket-client", requirements)

    def test_configure_script_writes_chinese_env_comments(self):
        script = self.read("scripts/configure_env.ps1")
        for expected in [
            "# 本文件只保存在你的电脑上",
            "# 是否跳过所有关键词扩展",
            "# DeepSeek API Key",
            "# DeepSeek 模型名称",
            "# AI Provider",
            "# Pinterest 登录 Cookie",
            "Reference Board Finder - 首次配置",
        ]:
            self.assertIn(expected, script)

    def test_configure_script_defaults_no_api_to_local_expansion(self):
        script = self.read("scripts/configure_env.ps1")
        env_example = self.read(".env.example")

        self.assertIn("没有 DeepSeek API 也可以继续使用本地关键词扩展", script)
        self.assertIn("DeepSeek / Claude / GPT", script)
        self.assertIn("AI_PROVIDER", script)
        self.assertIn("只用原始输入", script)
        self.assertIn("搜索结果很少", script)
        self.assertIn("Chrome", script)
        self.assertIn("自动检测", script)
        self.assertIn("重试检测", script)
        self.assertIn("手动粘贴", script)
        self.assertIn("Pinterest 专用登录窗口", script)
        self.assertIn("跳过", script)
        self.assertIn('Skip = "0"', script)
        self.assertIn("$PinterestLoginHelperScript --save-local", script)
        self.assertIn("已获取并验证 Pinterest 登录态", script)
        self.assertIn("Cookie 已保存，但 Pinterest 联网验证未通过", script)
        self.assertIn("点击右上角 Pinterest 状态重新打开配置", script)
        self.assertNotIn("$PinterestLoginHelperScript --save-local 2>&1", script)

        self.assertIn("DEEPSEEK_SKIP=0", env_example)
        self.assertIn("AI_PROVIDER=deepseek", env_example)
        self.assertIn("CLAUDE_API_KEY=", env_example)
        self.assertIn("OPENAI_API_KEY=", env_example)
        self.assertIn("有 API 用 DeepSeek，无 API 用本地扩展", env_example)
        self.assertIn("DEEPSEEK_SKIP=1", env_example)
        self.assertIn("只用原始输入", env_example)
        self.assertIn("专用登录窗口", env_example)


if __name__ == "__main__":
    unittest.main()

import unittest
from pathlib import Path
from tempfile import TemporaryDirectory


class StatusConfigTest(unittest.TestCase):
    def test_status_contract_has_safe_fields(self):
        from app import config

        payload = config.get_runtime_status()
        self.assertIn("pinterest", payload)
        self.assertIn("ai", payload)
        self.assertIn("deepseek", payload)

        pin = payload["pinterest"]
        self.assertIn("authenticated", pin)
        self.assertIn("status", pin)
        self.assertIn("source", pin)
        self.assertIn("message", pin)
        self.assertIn("attempts", pin)
        self.assertNotIn("PINTEREST_SESS", str(pin))
        self.assertNotIn("_pinterest_sess", str(pin))

        ai = payload["ai"]
        self.assertIn("provider", ai)
        self.assertIn("provider_label", ai)
        self.assertIn("mode", ai)
        self.assertIn("status", ai)
        self.assertIn("message", ai)
        self.assertIn("configured", ai)
        self.assertIn("enabled", ai)
        self.assertIn("local_fallback", ai)
        self.assertIn("raw_only", ai)
        self.assertIn("supported_providers", ai)
        self.assertNotIn("API_KEY", str(ai))

        ds = payload["deepseek"]
        self.assertIn("enabled", ds)
        self.assertIn("local_fallback", ds)
        self.assertIn("raw_only", ds)

        self.assertIn("sources", payload)
        self.assertIn("env", payload)
        self.assertIn("env_file_exists", payload["env"])

    def test_routes_exposes_status_endpoint(self):
        routes_text = Path("app/api/routes.py").read_text(encoding="utf-8")
        self.assertIn('@router.get("/status")', routes_text)
        self.assertIn('@router.get("/source-status")', routes_text)
        self.assertIn('@router.get("/ai/status")', routes_text)
        self.assertIn('@router.post("/ai/configure")', routes_text)
        self.assertIn('@router.get("/pinterest/status")', routes_text)
        self.assertIn('@router.post("/pinterest/test")', routes_text)
        self.assertIn('@router.post("/pinterest/configure")', routes_text)
        self.assertIn("get_runtime_status", routes_text)

    def test_frontend_status_chip_can_open_pinterest_configuration(self):
        html = Path("app/static/index.html").read_text(encoding="utf-8")
        self.assertIn('id="chip-pinterest"', html)
        self.assertIn('tabindex="0"', html)
        self.assertIn("openPinterestConfigure", html)
        self.assertIn('"/api/pinterest/configure"', html)

    def test_frontend_ai_status_can_open_ai_configuration(self):
        html = Path("app/static/index.html").read_text(encoding="utf-8")
        self.assertIn('id="chip-ai"', html)
        self.assertIn('id="ai-config-modal"', html)
        self.assertIn("renderAiStatus", html)
        self.assertIn("openAiConfigure", html)
        self.assertIn("saveAiConfigure", html)
        self.assertIn('"/api/ai/configure"', html)
        self.assertIn("AI 未配置", html)
        self.assertIn("本地关键词扩展", html)

    def test_pinterest_adapter_reads_reloaded_env_cookie(self):
        from app import config
        from app.adapters import pinterest

        old_base = config.BASE_DIR
        old_enabled = config.PINTEREST_ENABLED
        old_sess = config.PINTEREST_SESS
        old_env_exists = config.ENV_FILE_EXISTS
        with TemporaryDirectory() as tmp:
            config.BASE_DIR = Path(tmp)
            (config.BASE_DIR / ".env").write_text(
                "PINTEREST_ENABLED=1\nPINTEREST_SESS=NEW_SECRET\n",
                encoding="utf-8",
            )
            try:
                config.reload_runtime_config_from_env()
            finally:
                config.BASE_DIR = old_base

            cookies = pinterest._cookies()
            self.assertEqual("NEW_SECRET", cookies.get("_pinterest_sess"))
            self.assertNotIn("PINTEREST_SESS", str(config.get_runtime_status()["pinterest"]))

        config.PINTEREST_ENABLED = old_enabled
        config.PINTEREST_SESS = old_sess
        config.ENV_FILE_EXISTS = old_env_exists


if __name__ == "__main__":
    unittest.main()

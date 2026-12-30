import os
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch


class AiConfigTest(unittest.TestCase):
    def test_default_status_reports_local_keyword_fallback(self):
        from app import config

        with patch.object(config, "AI_PROVIDER", "deepseek"), patch.object(
            config, "AI_API_KEY", ""
        ), patch.object(config, "DEEPSEEK_SKIP", False):
            status = config.get_ai_status()

        self.assertEqual("deepseek", status["provider"])
        self.assertEqual("DeepSeek", status["provider_label"])
        self.assertEqual("local_fallback", status["mode"])
        self.assertEqual("not_configured", status["status"])
        self.assertFalse(status["configured"])
        self.assertTrue(status["local_fallback"])
        self.assertFalse(status["raw_only"])
        self.assertIn("本地关键词扩展", status["message"])

    def test_openai_status_uses_default_model_and_masks_secret(self):
        from app import config

        with patch.object(config, "AI_PROVIDER", "openai"), patch.object(
            config, "AI_API_KEY", "FAKE_TEST_KEY_0123456"
        ), patch.object(config, "OPENAI_MODEL", ""), patch.object(
            config, "DEEPSEEK_SKIP", False
        ):
            status = config.get_ai_status()

        self.assertEqual("openai", status["provider"])
        self.assertEqual("GPT / OpenAI", status["provider_label"])
        self.assertEqual(config.DEFAULT_AI_MODELS["openai"], status["model"])
        self.assertEqual("api_configured", status["mode"])
        self.assertTrue(status["configured"])
        self.assertEqual("FAKE*************3456", status["masked_key"])
        self.assertNotIn("FAKE_TEST_KEY_0123456", str(status))

    def test_update_env_preserves_pinterest_and_sets_selected_provider(self):
        from app import config

        old_base = config.BASE_DIR
        try:
            with TemporaryDirectory() as tmp:
                config.BASE_DIR = Path(tmp)
                env = config.BASE_DIR / ".env"
                env.write_text(
                    "PINTEREST_SESS=PIN_SECRET\n"
                    "PINTEREST_ENABLED=1\n"
                    "DEEPSEEK_SKIP=0\n",
                    encoding="utf-8",
                )

                status = config.configure_ai_provider("claude", "claude-secret-abc")
                text = env.read_text(encoding="utf-8")

            self.assertEqual("claude", status["provider"])
            self.assertTrue(status["configured"])
            self.assertIn("AI_PROVIDER=claude", text)
            self.assertIn("CLAUDE_API_KEY=claude-secret-abc", text)
            self.assertIn(f"CLAUDE_MODEL={config.DEFAULT_AI_MODELS['claude']}", text)
            self.assertIn("PINTEREST_SESS=PIN_SECRET", text)
            self.assertIn("PINTEREST_ENABLED=1", text)
            self.assertNotIn("OPENAI_API_KEY=claude-secret-abc", text)
        finally:
            config.BASE_DIR = old_base


class AiProviderExpansionTest(unittest.IsolatedAsyncioTestCase):
    async def test_configured_openai_provider_calls_generic_chat_completion(self):
        from app import llm

        async def fake_chat(provider, api_key, model, description, n, exclude, variant):
            self.assertEqual("openai", provider)
            self.assertEqual("secret", api_key)
            self.assertEqual("gpt-4.1-mini", model)
            return ["urban night market", "dense block axonometric"]

        with patch.object(llm, "DEEPSEEK_SKIP", False), patch.object(
            llm, "AI_PROVIDER", "openai"
        ), patch.object(llm, "AI_API_KEY", "secret"), patch.object(
            llm, "AI_MODEL", "gpt-4.1-mini"
        ), patch.object(
            llm, "_chat_completion_expand", side_effect=fake_chat
        ):
            queries = await llm.expand_queries("夜市街区", n=10)

        self.assertEqual(["urban night market", "dense block axonometric"], queries)

    async def test_api_provider_failure_falls_back_to_local_expansion(self):
        from app import llm

        async def fail_chat(*_args, **_kwargs):
            raise RuntimeError("provider unavailable")

        with patch.object(llm, "DEEPSEEK_SKIP", False), patch.object(
            llm, "AI_PROVIDER", "claude"
        ), patch.object(llm, "AI_API_KEY", "secret"), patch.object(
            llm, "AI_MODEL", "claude-3-5-haiku-latest"
        ), patch.object(
            llm, "_chat_completion_expand", side_effect=fail_chat
        ):
            queries = await llm.expand_queries("赛博朋克", n=8)

        self.assertGreaterEqual(len(queries), 6)
        self.assertIn("cyberpunk", " ".join(queries).lower())

    async def test_raw_skip_still_bypasses_api_and_local_fallback(self):
        from app import llm

        with patch.dict(os.environ, {"DEEPSEEK_SKIP": "1"}, clear=False):
            with patch.object(llm, "DEEPSEEK_SKIP", True), patch.object(
                llm, "AI_PROVIDER", "openai"
            ), patch.object(llm, "AI_API_KEY", "secret"), patch.object(
                llm, "_chat_completion_expand", side_effect=AssertionError("api used")
            ), patch.object(
                llm, "_fallback_expand", side_effect=AssertionError("fallback used")
            ):
                queries = await llm.expand_queries("现代街区 高架 夜景", n=10)

        self.assertEqual(["现代街区 高架 夜景"], queries)


if __name__ == "__main__":
    unittest.main()

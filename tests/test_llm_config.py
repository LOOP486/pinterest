import os
import unittest
from unittest.mock import patch


class LlmConfigTest(unittest.IsolatedAsyncioTestCase):
    async def test_deepseek_skip_uses_raw_prompt_without_fallback_expansion(self):
        with patch.dict(os.environ, {"DEEPSEEK_SKIP": "1"}, clear=False):
            from app import llm

            with patch.object(llm, "DEEPSEEK_SKIP", True), patch.object(
                llm, "_fallback_expand", side_effect=AssertionError("fallback used")
            ):
                queries = await llm.expand_queries("现代街区 高架 夜景", n=10)

        self.assertEqual(["现代街区 高架 夜景"], queries)

    async def test_no_api_uses_local_expansion_for_chinese_short_prompt(self):
        from app import llm

        with patch.object(llm, "DEEPSEEK_SKIP", False), patch.object(
            llm, "DEEPSEEK_API_KEY", ""
        ):
            queries = await llm.expand_queries("赛博朋克", n=10)

        self.assertGreaterEqual(len(queries), 8)
        joined = " ".join(queries).lower()
        self.assertIn("cyberpunk", joined)
        self.assertTrue(any("city" in q.lower() or "street" in q.lower() for q in queries))

    async def test_raw_mode_is_explicit_and_returns_one_query(self):
        from app import llm

        with patch.object(llm, "DEEPSEEK_SKIP", True), patch.object(
            llm, "DEEPSEEK_API_KEY", ""
        ):
            queries = await llm.expand_queries("赛博朋克", n=10)

        self.assertEqual(["赛博朋克"], queries)


if __name__ == "__main__":
    unittest.main()

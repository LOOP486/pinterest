import types
import unittest
from unittest.mock import patch


class _Cookie:
    def __init__(self, name: str, value: str):
        self.name = name
        self.value = value


class PinterestAuthTest(unittest.TestCase):
    def _detect(self, browser_cookie3_module):
        from app.pinterest_auth import detect_pinterest_session

        with patch.dict("sys.modules", {"browser_cookie3": browser_cookie3_module}):
            return detect_pinterest_session()

    def test_detect_uses_chrome_when_edge_fails(self):
        fake = types.SimpleNamespace()

        def edge(**_kwargs):
            raise RuntimeError("edge missing")

        def chrome(**_kwargs):
            return [_Cookie("_pinterest_sess", "SECRET_COOKIE"), _Cookie("x", "y")]

        def firefox(**_kwargs):
            return []

        def brave(**_kwargs):
            return []

        def chromium(**_kwargs):
            return []

        fake.edge = edge
        fake.chrome = chrome
        fake.firefox = firefox
        fake.brave = brave
        fake.chromium = chromium

        data = self._detect(fake)

        self.assertTrue(data["authenticated"])
        self.assertEqual("chrome", data["source"])
        self.assertEqual("SECRET_COOKIE", data["session"])
        self.assertGreaterEqual(len(data["attempts"]), 2)
        self.assertEqual("edge", data["attempts"][0]["browser"])
        self.assertFalse(data["attempts"][0]["ok"])
        self.assertEqual("chrome", data["attempts"][1]["browser"])
        self.assertTrue(data["attempts"][1]["ok"])
        self.assertNotIn("SECRET_COOKIE", str(data["attempts"]))

    def test_detect_returns_all_attempts_when_no_cookie(self):
        fake = types.SimpleNamespace()

        def edge(**_kwargs):
            raise RuntimeError("edge fail")

        def chrome(**_kwargs):
            raise RuntimeError("chrome fail")

        def firefox(**_kwargs):
            raise RuntimeError("firefox fail")

        def brave(**_kwargs):
            raise RuntimeError("brave fail")

        def chromium(**_kwargs):
            raise RuntimeError("chromium fail")

        fake.edge = edge
        fake.chrome = chrome
        fake.firefox = firefox
        fake.brave = brave
        fake.chromium = chromium

        data = self._detect(fake)

        self.assertFalse(data["authenticated"])
        self.assertIsNone(data["source"])
        self.assertEqual("", data["session"])
        self.assertEqual(
            ["edge", "chrome", "firefox", "brave", "chromium"],
            [item["browser"] for item in data["attempts"]],
        )
        self.assertTrue(all(item["ok"] is False for item in data["attempts"]))
        self.assertNotIn("_pinterest_sess", str(data["attempts"]))


if __name__ == "__main__":
    unittest.main()

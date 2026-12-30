import unittest

from app import runtime_status as rs


class RuntimeStatusTest(unittest.TestCase):
    def test_mask_secret(self):
        self.assertEqual("", rs.mask_secret(""))
        self.assertEqual("********", rs.mask_secret("12345678"))
        self.assertEqual("1234**cdef", rs.mask_secret("1234abcdef"))

    def test_initialize_pinterest_status_variants(self):
        env_missing = rs.initialize_pinterest_status(
            env_exists=False,
            enabled=True,
            cookie_value="",
            source=None,
            attempts=[],
        )
        self.assertEqual("env_missing", env_missing["status"])
        self.assertFalse(env_missing["authenticated"])

        cookie_missing = rs.initialize_pinterest_status(
            env_exists=True,
            enabled=True,
            cookie_value="",
            source=None,
            attempts=[],
        )
        self.assertEqual("cookie_missing", cookie_missing["status"])

        loaded = rs.initialize_pinterest_status(
            env_exists=True,
            enabled=True,
            cookie_value="abcd1234efgh5678",
            source="env",
            attempts=[{"browser": "env", "ok": True, "error": ""}],
        )
        self.assertEqual("cookie_loaded", loaded["status"])
        self.assertEqual("", loaded["cookie_masked"])

    def test_update_pinterest_status_no_plain_cookie_leak(self):
        rs.initialize_pinterest_status(
            env_exists=True,
            enabled=True,
            cookie_value="abcd1234efgh5678",
            source="env",
            attempts=[],
        )
        updated = rs.update_pinterest_status(
            status="auth_failed",
            message="failed",
            authenticated=False,
            error_code="http_403",
            error_text="HTTPStatusError",
            http_status=403,
            checked=True,
        )
        self.assertEqual("auth_failed", updated["status"])
        self.assertEqual("http_403", updated["last_error_code"])
        self.assertNotIn("efgh", str(updated))


if __name__ == "__main__":
    unittest.main()

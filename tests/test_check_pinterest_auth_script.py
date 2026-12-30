import importlib.util
import io
import json
import sys
import unittest
from pathlib import Path
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[1]
SCRIPT_PATH = ROOT / "scripts" / "check_pinterest_auth.py"


def _load_module():
    spec = importlib.util.spec_from_file_location("check_pinterest_auth", SCRIPT_PATH)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


class CheckPinterestAuthScriptTest(unittest.TestCase):
    def setUp(self):
        self.mod = _load_module()

    def test_validate_json_stdout_stays_machine_readable_when_import_logs_exist(self):
        def fake_validate(*_args, **_kwargs):
            print("[config] noisy startup log")
            return {
                "authenticated": True,
                "status": "auth_ok",
                "message": "ok",
                "source": "env",
                "last_error_code": "",
                "last_http_status": 200,
            }

        stdout = io.StringIO()
        stderr = io.StringIO()
        with (
            patch.object(
                self.mod, "_validate_pinterest_auth", side_effect=fake_validate
            ),
            patch.dict(
                sys.modules,
                {
                    "app.runtime_status": type(
                        "RuntimeStatus",
                        (),
                        {"STATUS_AUTH_OK": "auth_ok"},
                    )()
                },
            ),
            patch("sys.argv", ["check_pinterest_auth.py", "--validate", "--json"]),
            patch("sys.stdout", stdout),
            patch("sys.stderr", stderr),
        ):
            rc = self.mod.main()

        self.assertEqual(0, rc)
        payload = json.loads(stdout.getvalue())
        self.assertTrue(payload["authenticated"])
        self.assertEqual("auth_ok", payload["status"])
        self.assertNotIn("[config]", stdout.getvalue())
        self.assertNotIn("[config]", stderr.getvalue())

    def test_save_local_never_prints_candidate(self):
        result = dict(authenticated=True, session="FAKE_TEST_MARKER", source="mock")
        stdout, stderr = io.StringIO(), io.StringIO()
        with (
            patch.object(self.mod, "detect_pinterest_session", return_value=result),
            patch.object(
                self.mod, "_validate_pinterest_auth",
                return_value={"authenticated": True, "status": "auth_ok"},
            ) as validate,
            patch("app.config.update_dotenv_values") as save,
            patch("sys.argv", ["check_pinterest_auth.py", "--save-local", "--json"]),
            patch("sys.stdout", stdout),
            patch("sys.stderr", stderr),
        ):
            rc = self.mod.main()
        self.assertEqual(0, rc)
        validate.assert_called_once_with("FAKE_TEST_MARKER")
        save.assert_called_once_with({"PINTEREST_SESS": "FAKE_TEST_MARKER"})
        self.assertNotIn("FAKE_TEST_MARKER", stdout.getvalue() + stderr.getvalue())


if __name__ == "__main__":
    unittest.main()

import contextlib
import importlib.util
import io
import json
import os
import socket
import subprocess
import sys
import types
import unittest
from pathlib import Path
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[1]
SCRIPT_PATH = ROOT / "scripts" / "pinterest_login_helper.py"


def _load_helper_module():
    spec = importlib.util.spec_from_file_location("pinterest_login_helper", SCRIPT_PATH)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


class _DummyProc:
    def __init__(self):
        self._terminated = False

    def poll(self):
        return None if not self._terminated else 0

    def terminate(self):
        self._terminated = True

    def wait(self, timeout=None):
        return 0

    def kill(self):
        self._terminated = True


class PinterestLoginHelperTest(unittest.TestCase):
    def _start_mock(self, mock):
        mock.start()
        self.addCleanup(mock.stop)

    def setUp(self):
        self.helper = _load_helper_module()
        self.helper.PROFILE_DIR = ROOT / ".cache" / "fake-profile"
        if self._testMethodName in {"test_timeout_returns_unauthenticated", "test_run_helper_emits_progress_logs_to_stderr"}:
            self._start_mock(patch.object(self.helper, "extract_pinterest_session_from_profile", return_value=""))
            self._start_mock(patch.object(self.helper, "wait_for_debug_connection", return_value=True))

    def test_find_browser_executable_uses_edge_or_chrome(self):
        fake_edge = Path("C:/fake/msedge.exe")
        fake_chrome = Path("C:/fake/chrome.exe")
        with patch.object(
            self.helper, "_browser_candidates", return_value={"edge": [fake_edge], "chrome": [fake_chrome]}
        ), patch.object(
            Path, "exists", autospec=True, side_effect=lambda p: str(p) == str(fake_chrome)
        ):
            browser, exe = self.helper.find_browser_executable(preferred=("edge", "chrome"))
        self.assertEqual("chrome", browser)
        self.assertEqual(fake_chrome, exe)

    def test_find_free_port_returns_available_port(self):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            s.bind(("127.0.0.1", 9223))
            s.listen(1)
            port = self.helper.find_free_port(start=9223, end=9224)
        self.assertEqual(9224, port)

    def test_extract_pinterest_cookie(self):
        cookies = [
            {"name": "foo", "value": "bar"},
            {"name": "_pinterest_sess", "value": "SECRET"},
        ]
        self.assertEqual("SECRET", self.helper.extract_pinterest_session_from_cookies(cookies))

    def test_json_output_without_session_is_sanitized(self):
        with patch.object(
            self.helper,
            "run_helper",
            return_value={
                "authenticated": True,
                "source": "login_helper",
                "browser": "edge",
                "message": "ok",
                "session": "VERY_SECRET",
            },
        ), patch("sys.argv", ["pinterest_login_helper.py"]):
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = self.helper.main()
        payload = json.loads(buf.getvalue().strip())
        self.assertEqual(0, rc)
        self.assertTrue(payload["authenticated"])
        self.assertNotIn("session", payload)
        self.assertNotIn("VERY_SECRET", json.dumps(payload))

    def test_timeout_returns_unauthenticated(self):
        with patch.object(self.helper, "find_browser_executable", return_value=("edge", Path("C:/fake/msedge.exe"))), patch.object(
            self.helper, "find_free_port", return_value=9223
        ), patch.object(self.helper, "launch_login_browser", return_value=_DummyProc()), patch.object(
            self.helper, "wait_for_pinterest_session", return_value=""
        ):
            result = self.helper.run_helper(timeout_sec=1)
        self.assertFalse(result["authenticated"])
        self.assertIn("超时", result["message"])

    def test_run_helper_emits_progress_logs_to_stderr(self):
        stderr_buf = io.StringIO()
        with patch.object(
            self.helper, "find_browser_executable", return_value=("chrome", Path("C:/fake/chrome.exe"))
        ), patch.object(self.helper, "find_free_port", return_value=9234), patch.object(
            self.helper, "launch_login_browser", return_value=_DummyProc()
        ), patch.object(
            self.helper, "wait_for_debug_connection", return_value=True
        ), patch.object(
            self.helper, "wait_for_pinterest_session", return_value="SECRET"
        ), contextlib.redirect_stderr(stderr_buf):
            result = self.helper.run_helper(timeout_sec=10)

        logs = stderr_buf.getvalue()
        self.assertTrue(result["authenticated"])
        self.assertIn("正在启动 Pinterest 专用登录窗口", logs)
        self.assertIn("浏览器：Google Chrome", logs)
        self.assertIn("调试端口：9234", logs)
        self.assertIn("正在连接专用窗口", logs)
        self.assertIn("已连接专用窗口", logs)

    def test_cdp_websocket_suppresses_origin_header(self):
        class _FakeWebSocket:
            def __init__(self):
                self.sent = []
                self.replies = [
                    {"id": 1, "result": {}},
                    {"id": 2, "result": {"cookies": [{"name": "_pinterest_sess", "value": "SECRET"}]}},
                ]

            def send(self, payload):
                self.sent.append(json.loads(payload))

            def recv(self):
                return json.dumps(self.replies.pop(0))

            def close(self):
                pass

        fake_ws = _FakeWebSocket()
        fake_websocket_module = types.SimpleNamespace()
        fake_websocket_module.create_connection = lambda *args, **kwargs: fake_ws

        with patch.dict("sys.modules", {"websocket": fake_websocket_module}), patch.object(
            fake_websocket_module,
            "create_connection",
            return_value=fake_ws,
        ) as create:
            cookies = self.helper.get_cookies_via_cdp("ws://127.0.0.1:9223/devtools/page/abc")

        self.assertEqual("SECRET", self.helper.extract_pinterest_session_from_cookies(cookies))
        self.assertTrue(create.call_args.kwargs.get("suppress_origin"))
        self.assertIn("127.0.0.1", create.call_args.kwargs["http_no_proxy"])
        self.assertEqual("Network.getCookies", fake_ws.sent[1]["method"])
        self.assertEqual([self.helper.PINTEREST_URL], fake_ws.sent[1]["params"]["urls"])

    def test_launch_browser_allows_local_remote_debugging_origin(self):
        captured = {}

        def fake_popen(args, creationflags=0):
            captured["args"] = args
            return _DummyProc()

        with patch.object(self.helper.subprocess, "Popen", side_effect=fake_popen):
            self.helper.launch_login_browser(
                "edge",
                Path("C:/fake/msedge.exe"),
                9234,
            )

        args = captured["args"]
        self.assertIn("--remote-debugging-port=9234", args)
        self.assertIn("--remote-debugging-address=127.0.0.1", args)
        self.assertIn("--remote-allow-origins=http://127.0.0.1:9234,http://localhost:9234", args)

    def test_extract_session_from_profile_uses_isolated_cookie_db(self):
        class _Cookie:
            def __init__(self, name, value):
                self.name = name
                self.value = value

        fake_browser_cookie3 = types.SimpleNamespace()
        fake_browser_cookie3.edge = lambda **_kwargs: [
            _Cookie("x", "y"),
            _Cookie("_pinterest_sess", "PROFILE_SECRET"),
        ]
        profile_dir = Path("C:/fake/profile")

        with patch.dict("sys.modules", {"browser_cookie3": fake_browser_cookie3}), patch.object(
            Path,
            "exists",
            autospec=True,
            side_effect=lambda p: str(p).endswith("Cookies") or str(p).endswith("Local State"),
        ):
            session = self.helper.extract_pinterest_session_from_profile(
                "edge",
                profile_dir=profile_dir,
            )

        self.assertEqual("PROFILE_SECRET", session)

    def test_wait_for_session_falls_back_to_profile_when_cdp_rejected(self):
        with patch.object(
            self.helper,
            "fetch_debug_targets",
            return_value=[
                {
                    "type": "page",
                    "url": "https://ca.pinterest.com/",
                    "webSocketDebuggerUrl": "ws://127.0.0.1:9223/devtools/page/abc",
                }
            ],
        ), patch.object(self.helper, "get_cookies_via_cdp", side_effect=RuntimeError("cdp rejected")), patch.object(
            self.helper,
            "extract_pinterest_session_from_profile",
            return_value="PROFILE_SECRET",
        ), patch.object(
            self.helper,
            "validate_pinterest_session_value",
            return_value=(True, "auth_ok", "ok"),
        ):
            session = self.helper.wait_for_pinterest_session(
                port=9223,
                timeout_sec=1,
                poll_interval=1.0,
                browser_name="edge",
            )

        self.assertEqual("PROFILE_SECRET", session)

    def test_wait_for_session_ignores_stale_profile_cookie_from_before_login(self):
        with patch.object(
            self.helper,
            "fetch_debug_targets",
            return_value=[
                {
                    "type": "page",
                    "url": "https://www.pinterest.com/",
                    "webSocketDebuggerUrl": "ws://127.0.0.1:9223/devtools/page/abc",
                }
            ],
        ), patch.object(
            self.helper,
            "get_cookies_via_cdp",
            return_value=[{"name": "_pinterest_sess", "value": "STALE_SECRET"}],
        ), patch.object(
            self.helper,
            "extract_pinterest_session_from_profile",
            return_value="STALE_SECRET",
        ), patch.object(
            self.helper,
            "validate_pinterest_session_value",
            return_value=(False, "auth_failed", "old cookie is invalid"),
        ):
            session = self.helper.wait_for_pinterest_session(
                port=9223,
                timeout_sec=1,
                poll_interval=1.0,
                browser_name="edge",
                initial_session="STALE_SECRET",
            )

        self.assertEqual("", session)

    def test_wait_for_session_accepts_changed_cookie_after_validation(self):
        with patch.object(
            self.helper,
            "fetch_debug_targets",
            return_value=[
                {
                    "type": "page",
                    "url": "https://www.pinterest.com/",
                    "webSocketDebuggerUrl": "ws://127.0.0.1:9223/devtools/page/abc",
                }
            ],
        ), patch.object(
            self.helper,
            "get_cookies_via_cdp",
            return_value=[{"name": "_pinterest_sess", "value": "FRESH_SECRET"}],
        ), patch.object(
            self.helper,
            "extract_pinterest_session_from_profile",
            return_value="",
        ), patch.object(
            self.helper,
            "validate_pinterest_session_value",
            return_value=(True, "auth_ok", "ok"),
        ) as validate:
            session = self.helper.wait_for_pinterest_session(
                port=9223,
                timeout_sec=1,
                poll_interval=1.0,
                browser_name="edge",
                initial_session="STALE_SECRET",
            )

        self.assertEqual("FRESH_SECRET", session)
        validate.assert_called_once_with("FRESH_SECRET")

    def test_validate_session_value_adds_project_root_when_script_dir_is_only_path(self):
        old_path = list(self.helper.sys.path)
        old_modules = {
            name: self.helper.sys.modules.get(name)
            for name in ("app.adapters.pinterest", "app.config")
        }
        self.helper.sys.path = [str(self.helper.ROOT / "scripts")]

        class _Adapter:
            async def probe_auth(self, force=True, max_age_sec=0):
                return {
                    "authenticated": True,
                    "status": "auth_ok",
                    "message": "ok",
                }

        fake_pinterest = types.ModuleType("app.adapters.pinterest")
        fake_pinterest.PinterestAdapter = _Adapter
        fake_config = types.ModuleType("app.config")
        fake_config.PINTEREST_SESS = ""

        with patch.dict(
            "sys.modules",
            {
                "app.adapters.pinterest": fake_pinterest,
                "app.config": fake_config,
            },
        ):
            ok, status, message = self.helper.validate_pinterest_session_value("SECRET")

        self.assertTrue(ok)
        self.assertEqual("auth_ok", status)
        self.assertIn(str(self.helper.ROOT), self.helper.sys.path)

        self.helper.sys.path = old_path
        for name, module in old_modules.items():
            if module is None:
                self.helper.sys.modules.pop(name, None)
            else:
                self.helper.sys.modules[name] = module

    def test_script_can_import_app_when_launched_from_scripts_directory(self):
        env = dict(os.environ)
        env["PYTHONPATH"] = ""
        proc = subprocess.run(
            [
                sys.executable,
                "-c",
                "import pinterest_login_helper as h; "
                "print(str(h.ROOT in [__import__('pathlib').Path(p) for p in h.sys.path if p]))",
            ],
            cwd=str(ROOT / "scripts"),
            env=env,
            text=True,
            capture_output=True,
            timeout=30,
        )

        self.assertEqual(0, proc.returncode, proc.stderr)
        self.assertIn("True", proc.stdout)


if __name__ == "__main__":
    unittest.main()

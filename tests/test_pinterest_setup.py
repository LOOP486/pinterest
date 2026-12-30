import io
import json
import shutil
import subprocess
import sys
import urllib.error
from pathlib import Path
from unittest.mock import Mock, patch

import httpx
import pytest

from app import pinterest_auth as auth
from app.adapters import pinterest as pin
from scripts import check_pinterest_auth as check
from scripts import pinterest_login_helper as helper


@pytest.mark.parametrize(
    "default,first",
    [
        ("firefox", "firefox"),
        ("chrome", "chrome"),
        ("edge", "chrome"),
        (None, "chrome"),
    ],
)
def test_browser_order(default, first, tmp_path, monkeypatch):
    monkeypatch.setattr(auth, "default_browser", lambda: default)
    assert auth.browser_order()[0] == first
    paths = {name: [tmp_path / name] for name in ("edge", "chrome")}
    for candidate in paths.values():
        candidate[0].touch()
    monkeypatch.setattr(helper, "_browser_candidates", lambda: paths)
    monkeypatch.setattr(helper.shutil, "which", lambda _: None)
    assert helper.find_browser_executable()[0] == "chrome"
    paths["chrome"][0].unlink()
    assert helper.find_browser_executable()[0] == "edge"


def test_chrome_status_never_reads_session_or_saves(monkeypatch, capsys):
    monkeypatch.setattr(sys, "argv", ["check", "--chrome-status", "--json"])
    monkeypatch.setattr(check, "chrome_access_status", lambda: "in_use")
    with (
        patch.object(check, "detect_pinterest_session") as detect,
        patch("app.config.update_dotenv_values") as save,
    ):
        assert check.main() == 2
        assert json.loads(capsys.readouterr().out)["status"] == "in_use"
        detect.assert_not_called()
        save.assert_not_called()


@pytest.mark.parametrize(
    "error,expected",
    [
        ("Unable to get key for cookie decryption", "encryption"),
        ("Failed to find cookies for Chrome browser", "missing_profile"),
        ("Unable to read database file", "unreadable"),
    ],
)
def test_browser_errors_are_classified_without_leaking_details(error, expected):
    assert auth._err_text(Exception(error + " PRIVATE")) == expected


@pytest.mark.parametrize("status", ["network_error", "auth_ok", "auth_failed", "unauthenticated", "endpoint_changed"])
def test_detect_and_verify_once_before_save(monkeypatch, capsys, status):
    monkeypatch.setattr(
        sys, "argv", ["check", "--detect-validate", "--save-local", "--json"]
    )
    candidate = {"authenticated": True, "source": "chrome", "session": "PRIVATE"}
    with (
        patch.object(
            check, "detect_pinterest_session", return_value=candidate
        ) as detect,
        patch.object(
            check,
            "_validate_pinterest_auth",
            return_value={"status": status, "authenticated": status == "auth_ok"},
        ) as validate,
        patch("app.config.update_dotenv_values") as save,
    ):
        assert check.main() == (0 if status == "auth_ok" else 2)
        detect.assert_called_once_with()
        validate.assert_called_once_with("PRIVATE")
        assert save.called == (status == "auth_ok")
        out = capsys.readouterr().out
        assert "PRIVATE" not in out
        assert json.loads(out)["status"] == status


@pytest.mark.parametrize(
    "env,bypass,expected",
    [
        ({"https": "http://env"}, False, None),
        ({"all": "http://env"}, False, None),
        ({"no": "localhost"}, False, "http://system"),
        ({"http": "http://env"}, False, "http://system"),
        ({"no": "*"}, True, None),
    ],
)
def test_https_proxy_inheritance(env, bypass, expected, monkeypatch):
    monkeypatch.setattr(pin.urllib.request, "getproxies_environment", lambda: env)
    monkeypatch.setattr(
        pin.urllib.request,
        "getproxies_registry",
        lambda: {"https": "http://system"},
        raising=False,
    )
    monkeypatch.setattr(
        pin.urllib.request, "proxy_bypass_registry", lambda host: False, raising=False
    )
    monkeypatch.setattr(
        pin.urllib.request, "proxy_bypass_environment", lambda *args: bypass
    )
    with patch.object(httpx, "AsyncClient") as client:
        pin._pinterest_client({})
        options = client.call_args.kwargs
        assert options["trust_env"]
        assert options.get("proxy") == expected
        assert options["timeout"].connect >= 10 and options["timeout"].read >= 20


@pytest.mark.parametrize(
    "error", [httpx.ProxyError, httpx.ConnectError, httpx.ReadTimeout]
)
def test_safe_proxy_errors(error):
    status, _, message = pin._network_error(error("PRIVATE"))
    assert status == "network_error" and "请检查代理或网络" in message
    assert "PRIVATE" not in message


def test_local_debug_always_direct():
    opener = Mock()
    opener.open.return_value = io.BytesIO(b"[]")
    with patch.object(
        helper.urllib.request, "build_opener", return_value=opener
    ) as build:
        assert helper.fetch_debug_targets(9234) == []
        assert build.call_args.args[0].proxies == {}


def test_debug_disconnect_is_actionable(capsys):
    with (
        patch.object(
            helper, "fetch_debug_targets", side_effect=urllib.error.URLError("PRIVATE")
        ),
        patch.object(helper, "extract_pinterest_session_from_profile", return_value=""),
        patch.object(helper.time, "sleep"),
        pytest.raises(helper.LoginError, match="专用窗口"),
    ):
        helper.wait_for_pinterest_session(9234, timeout_sec=12)
    logs = capsys.readouterr().err
    assert "URLError" not in logs and "PRIVATE" not in logs


def test_network_error_stops_without_marking_session_invalid():
    with (
        patch.object(
            helper,
            "fetch_debug_targets",
            return_value=[
                {
                    "type": "page",
                    "url": helper.PINTEREST_URL,
                    "webSocketDebuggerUrl": "ws://127.0.0.1:9234",
                }
            ],
        ),
        patch.object(
            helper,
            "get_cookies_via_cdp",
            return_value=[{"name": "_pinterest_sess", "value": "PRIVATE"}],
        ),
        patch.object(
            helper,
            "validate_pinterest_session_value",
            return_value=(False, "network_error", "请检查代理或网络"),
        ) as validate,
        patch.object(helper, "extract_pinterest_session_from_profile", return_value=""),
        patch.object(helper.time, "sleep"),
    ):
        with pytest.raises(helper.LoginError, match="请检查代理或网络"):
            helper.wait_for_pinterest_session(9234, timeout_sec=10)
        validate.assert_called_once()


@pytest.mark.skipif(sys.platform != "win32", reason="Windows PowerShell wizard")
@pytest.mark.parametrize(
    "status,choices,expected",
    [
        ("auth_ok", "\n\n", ["detect"]),
        ("unauthenticated", "\n\nl\ns\n", ["detect", "helper"]),
        ("endpoint_changed", "\n\nl\ns\n", ["detect"]),
        ("cookie_missing", "\nl\ns\n", ["helper"]),
        ("cookie_missing", "\n\nl\ns\n", ["detect", "helper"]),
        ("network_error", "\n\nl\ns\n", ["detect"]),
    ],
)
def test_wizard_paths(tmp_path, status, choices, expected):
    scripts = tmp_path / "scripts"
    scripts.mkdir()
    wizard = scripts / "configure_env.ps1"
    shutil.copyfile(
        Path(__file__).resolve().parents[1] / "scripts" / wizard.name, wizard
    )
    checker = scripts / "check_pinterest_auth.py"
    checker.write_text(
        """import json, sys
from pathlib import Path
assert "--detect-validate" in sys.argv and "--save-local" in sys.argv
with Path("calls").open("a") as f:
    print("detect", file=f)
"""
        + f"status = {status!r}\n"
        + """
ok = status == "auth_ok"
if ok:
    Path(".env").write_text("PINTEREST_SESS=TEST_PLACEHOLDER")
print(json.dumps({"authenticated":ok, "source":"chrome", "status":status,
    "attempts":[{"browser":"chrome", "ok":ok, "error":"in_use"}]}))
sys.exit(0 if ok else 2)
""",
        encoding="utf-8",
    )
    (scripts / "pinterest_login_helper.py").write_text(
        """from pathlib import Path
with Path("calls").open("a") as f:
    print("helper", file=f)
print('{"authenticated":false,"message":"closed"}')
""",
        encoding="utf-8",
    )
    run = subprocess.run(
        [
            "powershell.exe",
            "-NoProfile",
            "-ExecutionPolicy",
            "Bypass",
            "-File",
            str(wizard),
            "-PythonCommand",
            sys.executable,
        ],
        cwd=tmp_path,
        input=choices.encode("ascii"),
        capture_output=True,
        timeout=15,
        check=False,
    )
    assert run.returncode == 0, run.stderr
    assert (tmp_path / "calls").read_text().splitlines() == expected
    assert b"TEST_PLACEHOLDER" not in run.stdout + run.stderr
    assert ("TEST_PLACEHOLDER" in (tmp_path / ".env").read_text(encoding="utf-8")) == (
        status == "auth_ok"
    )


def test_locked_chrome_stops_before_loading_browser_data(monkeypatch):
    monkeypatch.setattr(auth, "browser_order", lambda: ["chrome"])
    monkeypatch.setattr(auth, "chrome_access_status", lambda: "in_use")
    loader = Mock()
    monkeypatch.setitem(sys.modules, "browser_cookie3", loader)
    result = auth.detect_pinterest_session()
    assert not result["authenticated"]
    assert result["attempts"][0]["error"] == "in_use"
    loader.chrome.assert_not_called()


def test_windows_proxy_bypass_overrides_registry(monkeypatch):
    monkeypatch.setattr(pin.urllib.request, "getproxies_environment", dict)
    monkeypatch.setattr(
        pin.urllib.request,
        "getproxies_registry",
        lambda: {"https": "http://system"},
        raising=False,
    )
    monkeypatch.setattr(
        pin.urllib.request, "proxy_bypass_registry", lambda host: True, raising=False
    )
    with patch.object(httpx, "AsyncClient") as client:
        pin._pinterest_client({})
        assert client.call_args.kwargs["mounts"] == {"https://www.pinterest.com": None}


def test_proxy_auth_failure_does_not_request_pinterest_login():
    status, code, message = pin._classify_http_status(407)
    assert (status, code) == ("network_error", "proxy_auth")
    assert "请检查代理或网络" in message


def test_chrome_and_edge_never_share_login_profiles():
    assert helper._profile_dir("chrome") != helper._profile_dir("edge")
    assert helper._profile_dir("chrome").parent == helper.PROFILE_DIR.parent


def test_initial_network_failure_does_not_launch_login_or_reject_account():
    with (
        patch.object(
            helper, "find_browser_executable", return_value=("chrome", Path("fake"))
        ),
        patch.object(helper, "find_free_port", return_value=9234),
        patch.object(
            helper,
            "extract_pinterest_session_from_profile",
            return_value="TEST_PLACEHOLDER",
        ),
        patch.object(
            helper,
            "validate_pinterest_session_value",
            return_value=(False, "network_error", "请检查代理或网络"),
        ),
        patch.object(helper, "launch_login_browser") as launch,
    ):
        result = helper.run_helper()
        launch.assert_not_called()
        assert not result["authenticated"]
        assert "请检查代理或网络" in result["message"]
        assert "TEST_PLACEHOLDER" not in str(result)


@pytest.mark.parametrize(
    "code,body,expected",
    [
        (404, {"client_context": {"is_authenticated": False}}, "endpoint_changed"),
        (401, {}, "unauthenticated"),
        (403, {}, "auth_failed"),
        (204, {}, "parser_error"),
        (200, {"client_context": {"is_authenticated": False}}, "unauthenticated"),
        (
            200,
            {"client_context": {"is_authenticated": False}, "captcha": True},
            "auth_failed",
        ),
        (200, {"resource_response": {"data": {"id": "unknown"}}}, "parser_error"),
        (
            200,
            {
                "client_context": {"is_authenticated": True},
                "resource_response": {"data": {}, "error": True},
            },
            "auth_failed",
        ),
        (
            200,
            {
                "client_context": {"is_authenticated": True},
                "resource_response": {"data": {}},
            },
            "auth_ok",
        ),
    ],
)
def test_settings_probe(code, body, expected):
    import asyncio

    with (
        patch("app.config.PINTEREST_SESS", "SYNTHETIC"),
        patch.object(
            httpx.AsyncClient, "get", return_value=httpx.Response(code, json=body)
        ) as get,
    ):
        result = asyncio.run(pin.PinterestAdapter().probe_auth(force=True))
        assert "_auth" not in pin._cookies()
    assert result["status"] == expected
    assert result["authenticated"] is (expected == "auth_ok")
    assert result["last_http_status"] == code
    if code == 404:
        assert "Pinterest 接口返回 404，可能是接口路径已变化" in result["message"]
    get.assert_awaited_once()
    assert (
        get.call_args.args[0]
        == "https://www.pinterest.com/resource/UserSettingsResource/get/"
    )
    params = get.call_args.kwargs["params"]
    assert params["source_url"] == "/settings/"
    assert json.loads(params["data"]) == {"options": {}, "context": {}}


def test_anonymous_waits_quietly_until_login(capsys):
    def fake_session(value):
        return [{"name": "_pinterest_sess", "value": value}]

    target = {
        "type": "page",
        "url": helper.PINTEREST_URL,
        "webSocketDebuggerUrl": "ws://127.0.0.1:9234",
    }
    with (
        patch.object(helper, "fetch_debug_targets", return_value=[target]),
        patch.object(
            helper,
            "get_cookies_via_cdp",
            side_effect=[
                fake_session("GUEST"),
                fake_session("GUEST"),
                fake_session("SIGNEDIN"),
            ],
        ),
        patch.object(
            helper,
            "validate_pinterest_session_value",
            side_effect=[
                (False, "unauthenticated", "anonymous"),
                (True, "auth_ok", "ok"),
            ],
        ) as validate,
        patch.object(helper.time, "sleep"),
    ):
        assert helper.wait_for_pinterest_session(9234, timeout_sec=8) == "SIGNEDIN"
    assert validate.call_count == 2
    logs = capsys.readouterr().err
    assert logs.count("等待在浏览器窗口中完成登录（检测到匿名会话，尚未登录）") == 1
    assert all(x not in logs for x in ["404", "auth_failed", "GUEST", "SIGNEDIN"])


def test_probe_404_stops_helper_without_save(capsys, monkeypatch):
    monkeypatch.setattr(sys, "argv", ["helper", "--save-local"])
    with (
        patch.object(
            helper, "find_browser_executable", return_value=("chrome", Path("fake"))
        ),
        patch.object(helper, "find_free_port", return_value=9234),
        patch.object(
            helper, "extract_pinterest_session_from_profile", return_value="FAKE"
        ),
        patch.object(httpx.AsyncClient, "get", return_value=httpx.Response(404)) as get,
        patch.object(
            helper, "launch_login_browser", side_effect=AssertionError
        ) as launch,
        patch("app.config.update_dotenv_values") as save,
    ):
        assert helper.main() == 2
    assert "接口返回 404" in json.loads(capsys.readouterr().out)["message"]
    get.assert_awaited_once()
    launch.assert_not_called()
    save.assert_not_called()


def test_mock_login_persists_only_verified_session(tmp_path, monkeypatch, capsys):
    from app import config

    assert config.BASE_DIR == tmp_path
    monkeypatch.setattr(sys, "argv", ["helper", "--save-local"])
    signed_in = {
        "client_context": {"is_authenticated": True},
        "resource_response": {"data": {}},
    }
    with (
        patch.object(
            helper, "find_browser_executable", return_value=("chrome", Path("fake"))
        ),
        patch.object(helper, "find_free_port", return_value=9234),
        patch.object(
            helper, "extract_pinterest_session_from_profile", return_value="GUEST"
        ),
        patch.object(helper, "launch_login_browser"),
        patch.object(helper, "wait_for_debug_connection", return_value=True),
        patch.object(helper, "fetch_debug_targets", return_value=[]),
        patch.object(
            helper, "choose_target", return_value={"webSocketDebuggerUrl": "mock"}
        ),
        patch.object(
            helper,
            "get_cookies_via_cdp",
            return_value=[{"name": "_pinterest_sess", "value": "SIGNEDIN"}],
        ),
        patch.object(
            httpx.AsyncClient,
            "get",
            side_effect=[
                httpx.Response(401),
                httpx.Response(200, json=signed_in),
                httpx.Response(200, json=signed_in),
            ],
        ) as get,
    ):
        assert helper.main() == 0
        output = capsys.readouterr()
        assert json.loads(output.out)["authenticated"]
        assert all(x not in output.out + output.err for x in ["GUEST", "SIGNEDIN"])
        assert "检测到匿名会话" in output.err
        assert config.PINTEREST_SESS == ""
        assert check._validate_pinterest_auth()["status"] == "auth_ok"
        assert config.PINTEREST_SESS == "SIGNEDIN"
        assert get.await_count == 3

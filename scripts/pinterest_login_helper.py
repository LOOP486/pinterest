import argparse
import asyncio
import contextlib
import io
import json
import os
import shutil
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Tuple


ROOT = Path(__file__).resolve().parents[1]
PROFILE_DIR = ROOT / "data" / "browser_profile" / "pinterest_login"
BROWSER_PREFS = ("edge", "chrome")
PINTEREST_URL = "https://www.pinterest.com/"

if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


def _log(message: str = "") -> None:
    print(message, file=sys.stderr, flush=True)


def _json_result(
    authenticated: bool,
    source: str,
    browser: Optional[str],
    message: str,
    session: str = "",
) -> Dict[str, Any]:
    payload: Dict[str, Any] = {
        "authenticated": bool(authenticated),
        "source": source,
        "browser": browser,
        "message": message,
    }
    if session:
        payload["session"] = session
    return payload


def get_browser_label(browser: Optional[str]) -> str:
    name = (browser or "").strip().lower()
    if name == "edge":
        return "Microsoft Edge"
    if name == "chrome":
        return "Google Chrome"
    if browser:
        return browser
    return "Unknown"


def _browser_candidates() -> Dict[str, List[Path]]:
    local = Path(str(Path.home())) / "AppData" / "Local"
    program_files = Path(str(Path("C:/Program Files")))
    program_files_x86 = Path(str(Path("C:/Program Files (x86)")))
    return {
        "edge": [
            local / "Microsoft" / "Edge" / "Application" / "msedge.exe",
            program_files / "Microsoft" / "Edge" / "Application" / "msedge.exe",
            program_files_x86 / "Microsoft" / "Edge" / "Application" / "msedge.exe",
        ],
        "chrome": [
            local / "Google" / "Chrome" / "Application" / "chrome.exe",
            program_files / "Google" / "Chrome" / "Application" / "chrome.exe",
            program_files_x86 / "Google" / "Chrome" / "Application" / "chrome.exe",
        ],
    }


def find_browser_executable(preferred: Iterable[str] = BROWSER_PREFS) -> Tuple[Optional[str], Optional[Path]]:
    candidates = _browser_candidates()
    for name in preferred:
        for exe in candidates.get(name, []):
            if exe.exists():
                return name, exe
        which_name = "msedge.exe" if name == "edge" else "chrome.exe"
        found = shutil.which(which_name)
        if found:
            return name, Path(found)
    return None, None


def find_free_port(start: int = 9223, end: int = 9240) -> Optional[int]:
    for port in range(start, end + 1):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            try:
                sock.bind(("127.0.0.1", port))
            except OSError:
                continue
            return port
    return None


def extract_pinterest_session_from_cookies(cookies: Iterable[Dict[str, Any]]) -> str:
    for cookie in cookies:
        if str(cookie.get("name", "")) == "_pinterest_sess":
            value = str(cookie.get("value", "")).strip()
            if value:
                return value
    return ""


def has_pinterest_domain_cookie(cookies: Iterable[Dict[str, Any]]) -> bool:
    for cookie in cookies:
        domain = str(cookie.get("domain", "")).lower()
        if "pinterest.com" in domain:
            return True
    return False


def extract_pinterest_session_from_profile(
    browser_name: str,
    profile_dir: Path = PROFILE_DIR,
) -> str:
    cookie_file = profile_dir / "Default" / "Network" / "Cookies"
    key_file = profile_dir / "Local State"
    if not cookie_file.exists() or not key_file.exists():
        return ""

    try:
        import browser_cookie3
    except Exception:
        return ""

    loader_name = "edge" if browser_name == "edge" else "chrome"
    loader = getattr(browser_cookie3, loader_name, None)
    if loader is None:
        return ""

    try:
        jar = loader(
            cookie_file=str(cookie_file),
            key_file=str(key_file),
            domain_name=".pinterest.com",
        )
    except Exception:
        return ""

    for cookie in jar:
        if getattr(cookie, "name", "") == "_pinterest_sess":
            value = str(getattr(cookie, "value", "")).strip()
            if value:
                return value
    return ""


def validate_pinterest_session_value(session: str) -> Tuple[bool, str, str]:
    value = str(session or "").strip()
    if not value:
        return False, "cookie_missing", "未读取到 _pinterest_sess。"

    if str(ROOT) not in sys.path:
        sys.path.insert(0, str(ROOT))

    old_session = os.environ.get("PINTEREST_SESS")
    old_enabled = os.environ.get("PINTEREST_ENABLED")
    config_module = None
    missing = object()
    old_config_session = missing
    old_config_enabled = missing
    try:
        os.environ["PINTEREST_SESS"] = value
        os.environ["PINTEREST_ENABLED"] = "1"
        captured = io.StringIO()
        with contextlib.redirect_stdout(captured):
            from app import config as app_config
            from app.adapters.pinterest import PinterestAdapter

            config_module = app_config
            old_config_session = getattr(app_config, "PINTEREST_SESS", missing)
            old_config_enabled = getattr(app_config, "PINTEREST_ENABLED", missing)
            app_config.PINTEREST_SESS = value
            app_config.PINTEREST_ENABLED = True
            adapter = PinterestAdapter()
            result = asyncio.run(adapter.probe_auth(force=True, max_age_sec=0))
    except Exception as exc:
        return False, type(exc).__name__, "Pinterest 联网验证失败。"
    finally:
        if config_module is not None:
            if old_config_session is missing:
                try:
                    delattr(config_module, "PINTEREST_SESS")
                except Exception:
                    pass
            else:
                config_module.PINTEREST_SESS = old_config_session
            if old_config_enabled is missing:
                try:
                    delattr(config_module, "PINTEREST_ENABLED")
                except Exception:
                    pass
            else:
                config_module.PINTEREST_ENABLED = old_config_enabled
        if old_session is None:
            os.environ.pop("PINTEREST_SESS", None)
        else:
            os.environ["PINTEREST_SESS"] = old_session
        if old_enabled is None:
            os.environ.pop("PINTEREST_ENABLED", None)
        else:
            os.environ["PINTEREST_ENABLED"] = old_enabled

    status = str(result.get("status") or "")
    message = str(result.get("message") or "")
    return bool(result.get("authenticated")) and status == "auth_ok", status, message


def fetch_debug_targets(port: int, timeout: float = 2.0) -> List[Dict[str, Any]]:
    req = urllib.request.Request(f"http://127.0.0.1:{port}/json")
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        payload = resp.read().decode("utf-8", errors="replace")
    data = json.loads(payload)
    if isinstance(data, list):
        return [item for item in data if isinstance(item, dict)]
    return []


def choose_target(targets: List[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    pages = [t for t in targets if t.get("type") == "page" and t.get("webSocketDebuggerUrl")]
    if not pages:
        return None
    pin_pages = [t for t in pages if "pinterest.com" in str(t.get("url", "")).lower()]
    if pin_pages:
        return pin_pages[0]
    return pages[0]


def cdp_call(ws: Any, call_id: int, method: str, params: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    payload: Dict[str, Any] = {"id": call_id, "method": method}
    if params:
        payload["params"] = params
    ws.send(json.dumps(payload))
    while True:
        raw = ws.recv()
        msg = json.loads(raw)
        if msg.get("id") == call_id:
            return msg


def get_cookies_via_cdp(websocket_url: str, timeout: float = 4.0) -> List[Dict[str, Any]]:
    import websocket

    # Recent Chromium/Edge builds reject DevTools WebSocket handshakes
    # with unexpected Origin headers. `websocket-client` adds Origin by
    # default, so suppress it for localhost CDP connections.
    ws = websocket.create_connection(
        websocket_url,
        timeout=timeout,
        suppress_origin=True,
    )
    try:
        cdp_call(ws, 1, "Network.enable")
        msg = cdp_call(ws, 2, "Network.getCookies", {"urls": [PINTEREST_URL]})
        return (msg.get("result") or {}).get("cookies") or []
    finally:
        ws.close()


def wait_for_debug_connection(port: int, timeout_sec: int = 20, poll_interval: float = 0.5) -> bool:
    deadline = time.time() + timeout_sec
    while time.time() < deadline:
        try:
            fetch_debug_targets(port)
            return True
        except Exception:
            pass
        time.sleep(poll_interval)
    return False


def wait_for_pinterest_session(
    port: int,
    timeout_sec: int = 300,
    poll_interval: float = 2.0,
    browser_name: str = "edge",
    initial_session: str = "",
) -> str:
    max_checks = max(1, int(timeout_sec / poll_interval))
    baseline_session = str(initial_session or "").strip()
    rejected_sessions = set()

    def accept_candidate(candidate: str, check_no: int, source_label: str) -> str:
        session = str(candidate or "").strip()
        if not session:
            return ""
        if session == baseline_session:
            _log(
                f"[检测 {check_no}/{max_checks}] 检测到旧登录 Cookie，等待你在专用窗口完成重新登录..."
            )
            return ""
        if session in rejected_sessions:
            return ""
        ok, status, message = validate_pinterest_session_value(session)
        if ok:
            _log(f"[检测 {check_no}/{max_checks}] 已验证 Pinterest 登录态，来源：{source_label}")
            return session
        rejected_sessions.add(session)
        detail = status or "auth_failed"
        if message:
            detail = f"{detail}：{message}"
        _log(f"[检测 {check_no}/{max_checks}] 读取到 Cookie，但联网验证未通过（{detail}）")
        return ""

    for idx in range(max_checks):
        check_no = idx + 1
        cdp_failed = False
        try:
            targets = fetch_debug_targets(port)
            target = choose_target(targets)
            if target:
                try:
                    cookies = get_cookies_via_cdp(str(target["webSocketDebuggerUrl"]))
                    session = extract_pinterest_session_from_cookies(cookies)
                    if session:
                        accepted = accept_candidate(session, check_no, "专用登录窗口")
                        if accepted:
                            return accepted
                    if session:
                        pass
                    elif has_pinterest_domain_cookie(cookies):
                        _log(f"[检测 {check_no}/{max_checks}] 已检测到 pinterest.com cookie，但未找到登录 cookie")
                    else:
                        _log(f"[检测 {check_no}/{max_checks}] 未检测到 _pinterest_sess")
                except Exception as exc:
                    cdp_failed = True
                    _log(f"[检测 {check_no}/{max_checks}] CDP 检测失败：{type(exc).__name__}，尝试读取专用 Profile")
            else:
                _log(f"[检测 {check_no}/{max_checks}] 未检测到 _pinterest_sess")
        except Exception as exc:
            cdp_failed = True
            _log(f"[检测 {check_no}/{max_checks}] 检测失败：{type(exc).__name__}")

        profile_session = extract_pinterest_session_from_profile(browser_name)
        if profile_session:
            suffix = "（CDP 不可用，已改用专用 Profile）" if cdp_failed else "（专用 Profile）"
            accepted = accept_candidate(profile_session, check_no, f"专用登录窗口{suffix}")
            if accepted:
                return accepted

        if idx < max_checks - 1:
            time.sleep(poll_interval)
    return ""


def launch_login_browser(browser_name: str, browser_exe: Path, port: int) -> subprocess.Popen:
    PROFILE_DIR.mkdir(parents=True, exist_ok=True)
    args = [
        str(browser_exe),
        f"--remote-debugging-port={port}",
        "--remote-debugging-address=127.0.0.1",
        f"--remote-allow-origins=http://127.0.0.1:{port},http://localhost:{port}",
        f"--user-data-dir={PROFILE_DIR}",
        "--no-first-run",
        "--no-default-browser-check",
        "--new-window",
        PINTEREST_URL,
    ]
    creationflags = getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
    return subprocess.Popen(args, creationflags=creationflags)


def run_helper(timeout_sec: int = 300) -> Dict[str, Any]:
    browser_name, browser_exe = find_browser_executable()
    if not browser_name or not browser_exe:
        return _json_result(
            authenticated=False,
            source="login_helper",
            browser=None,
            message="未找到 Edge 或 Chrome，可改用手动粘贴 PINTEREST_SESS。",
        )

    port = find_free_port()
    if not port:
        return _json_result(
            authenticated=False,
            source="login_helper",
            browser=browser_name,
            message="未找到可用调试端口（9223-9240）。",
        )

    proc: Optional[subprocess.Popen] = None
    try:
        initial_session = extract_pinterest_session_from_profile(browser_name)
        if initial_session:
            ok, status, message = validate_pinterest_session_value(initial_session)
            if ok:
                _log("专用 Profile 中已有有效 Pinterest 登录态，已复用。")
                return _json_result(
                    authenticated=True,
                    source="login_helper_profile",
                    browser=browser_name,
                    message="已验证并复用专用 Profile 中的 Pinterest 登录态。",
                    session=initial_session,
                )
            detail = status or "auth_failed"
            if message:
                detail = f"{detail}：{message}"
            _log(f"专用 Profile 中存在旧 Cookie，但验证未通过（{detail}）。")
        _log("正在启动 Pinterest 专用登录窗口...")
        _log(f"浏览器：{get_browser_label(browser_name)}")
        _log(f"专用 Profile：{PROFILE_DIR.relative_to(ROOT).as_posix()}")
        _log(f"调试端口：{port}")
        if initial_session:
            _log("检测到专用 Profile 中已有旧 Cookie，本轮会等待新的有效登录验证。")
        _log("")
        proc = launch_login_browser(browser_name, browser_exe, port)
        _log("正在连接专用窗口...")
        if wait_for_debug_connection(port=port):
            _log("已连接专用窗口。")
        else:
            _log("未能立即连接专用窗口，将继续尝试检测登录态。")
        _log("")
        _log("请在右侧 Pinterest 窗口完成登录。")
        _log("工具会每 2 秒自动检测一次登录态，最长等待 5 分钟。")
        _log("")
        session = wait_for_pinterest_session(
            port=port,
            timeout_sec=timeout_sec,
            browser_name=browser_name,
            initial_session=initial_session,
        )
        if session:
            return _json_result(
                authenticated=True,
                source="login_helper",
                browser=browser_name,
                message="已从专用登录窗口获取并验证 Pinterest 登录态。",
                session=session,
            )
        return _json_result(
            authenticated=False,
            source="login_helper",
            browser=browser_name,
            message="等待登录超时。请确认已在专用窗口完成 Pinterest 登录。",
        )
    except Exception as exc:
        return _json_result(
            authenticated=False,
            source="login_helper",
            browser=browser_name,
            message=f"登录助手异常：{type(exc).__name__}",
        )
    finally:
        if proc and proc.poll() is None:
            try:
                proc.terminate()
                proc.wait(timeout=5)
            except Exception:
                try:
                    proc.kill()
                except Exception:
                    pass


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--timeout", type=int, default=300)
    parser.add_argument("--save-local", action="store_true")
    args = parser.parse_args()

    try:
        result = run_helper(timeout_sec=args.timeout)
        if args.save_local and result.get("authenticated"):
            from app.config import update_dotenv_values
            update_dotenv_values({"PINTEREST_SESS": result["session"]})
        output = {key: result.get(key) for key in ("authenticated", "source", "browser", "message")}
        print(json.dumps(output, ensure_ascii=False))
        return 0 if bool(result.get("authenticated")) else 2
    except Exception as exc:
        print(
            json.dumps(
                _json_result(
                    authenticated=False,
                    source="login_helper",
                    browser=None,
                    message=f"脚本异常：{type(exc).__name__}",
                ),
                ensure_ascii=False,
            )
        )
        return 1


if __name__ == "__main__":
    raise SystemExit(main())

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
import urllib.request
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Tuple


ROOT = Path(__file__).resolve().parents[1]
PROFILE_DIR = ROOT / "data" / "browser_profile" / "pinterest_login"
PINTEREST_URL = "https://www.pinterest.com/"
ANONYMOUS_WAIT = "等待在浏览器窗口中完成登录（检测到匿名会话，尚未登录）"
LOGIN_PENDING = {"auth_failed", "cookie_expired", "unauthenticated"}

if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


class LoginError(Exception):
    """Actionable, safe to show in the wizard."""


def _profile_dir(browser: str) -> Path:
    # Keep existing Edge profiles separate from Chrome data.
    return PROFILE_DIR.with_name("pinterest_login_chrome") if browser == "chrome" else PROFILE_DIR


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
    local = Path(os.getenv("LOCALAPPDATA") or Path.home() / "AppData" / "Local")
    program_files = Path(os.getenv("ProgramFiles") or "C:/Program Files")
    program_files_x86 = Path(os.getenv("ProgramFiles(x86)") or "C:/Program Files (x86)")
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


def find_browser_executable(preferred: Optional[Iterable[str]] = None) -> Tuple[Optional[str], Optional[Path]]:
    from app.pinterest_auth import browser_order

    candidates = _browser_candidates()
    if preferred is None:
        preferred = [name for name in browser_order() if name in candidates]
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


def extract_pinterest_session_from_profile(
    browser_name: str,
    profile_dir: Optional[Path] = None,
) -> str:
    profile_dir = profile_dir or _profile_dir(browser_name)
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

    try:
        with contextlib.redirect_stdout(io.StringIO()):
            from app import config
            from app.adapters.pinterest import PinterestAdapter

            previous = config.PINTEREST_SESS
            try:
                config.PINTEREST_SESS = value
                result = asyncio.run(PinterestAdapter().probe_auth(force=True, max_age_sec=0))
            finally:
                config.PINTEREST_SESS = previous
    except Exception as exc:
        return False, type(exc).__name__, "Pinterest 联网验证失败。"

    status = str(result.get("status") or "")
    message = str(result.get("message") or "")
    return bool(result.get("authenticated")) and status == "auth_ok", status, message


def fetch_debug_targets(port: int, timeout: float = 2.0) -> List[Dict[str, Any]]:
    req = urllib.request.Request(f"http://127.0.0.1:{port}/json")
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    with opener.open(req, timeout=timeout) as resp:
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
        http_no_proxy=["127.0.0.1", "localhost", "::1"],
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
    browser_name: str = "chrome",
    initial_session: str = "",
) -> str:
    max_checks = max(1, int(timeout_sec / poll_interval))
    baseline_session = str(initial_session or "").strip()
    rejected_sessions = set()
    anonymous_reported = False
    disconnects = 0
    communication_errors = 0
    deadline = time.monotonic() + timeout_sec

    def accept_candidate(candidate: str, check_no: int, source_label: str) -> str:
        nonlocal anonymous_reported
        session = str(candidate or "").strip()
        if not session:
            return ""
        if session in rejected_sessions:
            return ""
        if session == baseline_session:
            rejected_sessions.add(session)
            return ""
        ok, status, message = validate_pinterest_session_value(session)
        if ok:
            _log(f"[检测 {check_no}/{max_checks}] 已验证 Pinterest 登录态，来源：{source_label}")
            return session
        if status not in LOGIN_PENDING:
            raise LoginError(message or "Pinterest 联网验证中断，请检查代理或网络后重试。")
        rejected_sessions.add(session)
        if status == "unauthenticated":
            if not anonymous_reported:
                _log(ANONYMOUS_WAIT)
                anonymous_reported = True
        else:
            _log(message or "请在专用窗口完成登录和验证。")
        return ""

    for idx in range(max_checks):
        if time.monotonic() >= deadline:
            break
        check_no = idx + 1
        try:
            target = choose_target(fetch_debug_targets(port))
            disconnects = 0
        except (OSError, ValueError):
            disconnects += 1
            target = None
            if disconnects == 1:
                _log("无法连接本机专用窗口，请保持窗口打开，检查本机调试端口是否被拦截。")

        if target:
            try:
                cookies = get_cookies_via_cdp(str(target["webSocketDebuggerUrl"]))
            except Exception:
                communication_errors += 1
                if communication_errors == 1:
                    _log("本机专用窗口通信失败，请保持窗口打开。正在检查专用浏览器资料。")
            else:
                communication_errors = 0
                session = extract_pinterest_session_from_cookies(cookies)
                if session:
                    accepted = accept_candidate(session, check_no, "专用登录窗口")
                    if accepted:
                        return accepted
                elif idx == 0:
                    _log("等待你在专用窗口完成 Pinterest 登录和验证。")

        if not target or communication_errors:
            profile_session = extract_pinterest_session_from_profile(browser_name)
            if profile_session:
                accepted = accept_candidate(profile_session, check_no, "专用浏览器资料")
                if accepted:
                    return accepted
        if disconnects >= 3 or communication_errors >= 3:
            raise LoginError("本机专用窗口已断开。请重新打开专用窗口并保持打开，检查本机调试端口是否被拦截。")
        if idx < max_checks - 1:
            time.sleep(min(poll_interval, max(0, deadline - time.monotonic())))
    return ""


def launch_login_browser(browser_name: str, browser_exe: Path, port: int) -> subprocess.Popen:
    profile = _profile_dir(browser_name)
    profile.mkdir(parents=True, exist_ok=True)
    args = [
        str(browser_exe),
        f"--remote-debugging-port={port}",
        "--remote-debugging-address=127.0.0.1",
        f"--remote-allow-origins=http://127.0.0.1:{port},http://localhost:{port}",
        f"--user-data-dir={profile}",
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
            message="未找到 Chrome 或 Edge，可改用手动粘贴 PINTEREST_SESS。",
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
            if status not in LOGIN_PENDING:
                raise LoginError(message or "Pinterest 联网验证中断，请检查代理或网络后重试。")
            if status == "unauthenticated":
                _log(ANONYMOUS_WAIT)
            else:
                _log(message or "请在专用窗口完成登录和验证。")
        _log("正在启动 Pinterest 专用登录窗口...")
        _log(f"浏览器：{get_browser_label(browser_name)}")
        _log(f"专用 Profile：{_profile_dir(browser_name).relative_to(ROOT).as_posix()}")
        _log(f"调试端口：{port}")
        _log("")
        proc = launch_login_browser(browser_name, browser_exe, port)
        _log("正在连接专用窗口...")
        if wait_for_debug_connection(port=port):
            _log("已连接专用窗口。")
        else:
            _log("未能立即连接专用窗口，将继续尝试检测登录态。")
        _log("")
        _log("请在专用窗口完成 Pinterest 登录和验证。")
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
    except LoginError as exc:
        return _json_result(False, "login_helper", browser_name, str(exc))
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
        print(json.dumps(output))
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

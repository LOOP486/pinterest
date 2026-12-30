from __future__ import annotations

import os
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional

BROWSER_LABELS = {
    "chrome": "Google Chrome",
    "edge": "Microsoft Edge",
    "firefox": "Mozilla Firefox",
    "brave": "Brave",
    "chromium": "Chromium",
}


def default_browser() -> Optional[str]:
    if sys.platform != "win32":
        return None
    import winreg

    path = r"Software\Microsoft\Windows\Shell\Associations\UrlAssociations\https\UserChoice"
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, path) as key:
            prog_id = winreg.QueryValueEx(key, "ProgId")[0].lower()
    except OSError:
        return None
    for name in BROWSER_LABELS:
        if prog_id.startswith("msedge" if name == "edge" else name):
            return name
    return None


def browser_order() -> list[str]:
    preferred = default_browser()
    names = list(BROWSER_LABELS)
    # Keep Chrome ahead of Edge even on machines with the Windows default.
    if preferred in names and preferred != "edge":
        names.remove(preferred)
        names.insert(0, preferred)
    return names


def chrome_access_status() -> str:
    """Check sharing permissions only. Never read data, load keys or copy files."""
    if sys.platform != "win32" or not os.getenv("LOCALAPPDATA"):
        return "unknown"
    # The Windows CRT maps both sharing violations and ACL errors to EACCES.
    import _winapi

    folder = Path(os.environ["LOCALAPPDATA"]) / "Google/Chrome/User Data/Default"
    for path in (folder / "Cookies", folder / "Network/Cookies"):
        try:
            share_read_write_delete = 1 | 2 | 4
            handle = _winapi.CreateFile(
                str(path),
                _winapi.GENERIC_READ,
                share_read_write_delete,
                0,
                _winapi.OPEN_EXISTING,
                0,
                0,
            )
            _winapi.CloseHandle(handle)
            return "available"
        except FileNotFoundError:
            continue
        except OSError as exc:
            return "in_use" if getattr(exc, "winerror", None) == 32 else "unreadable"
    # Other profiles and managed installations can use a different directory.
    return "unknown"


def _err_text(exc: Exception) -> str:
    reason = str(exc).lower()
    if "decrypt" in reason or "app-bound" in reason:
        return "encryption"
    if "failed to find cookies" in reason:
        return "missing_profile"
    if getattr(exc, "winerror", None) == 32 or "database is locked" in reason:
        return "in_use"
    if isinstance(exc, PermissionError) or "unable to read database" in reason:
        return "unreadable"
    return type(exc).__name__


def detect_pinterest_session() -> Dict[str, Any]:
    attempts: List[Dict[str, Any]] = []

    try:
        import browser_cookie3
    except Exception as exc:
        attempts.append(
            {
                "browser": "browser_cookie3",
                "label": "browser_cookie3",
                "ok": False,
                "error": _err_text(exc),
            }
        )
        return {
            "session": "",
            "source": None,
            "authenticated": False,
            "attempts": attempts,
        }

    for browser in browser_order():
        label = BROWSER_LABELS[browser]
        if browser == "chrome":
            access = chrome_access_status()
            if access in {"unreadable", "in_use"}:
                attempts.append(
                    {"browser": browser, "label": label, "ok": False, "error": access}
                )
                continue
        fn = getattr(browser_cookie3, browser, None)
        if fn is None:
            attempts.append(
                {
                    "browser": browser,
                    "label": label,
                    "ok": False,
                    "error": "unsupported",
                }
            )
            continue

        try:
            jar = fn(domain_name=".pinterest.com")
            cookie_val: Optional[str] = None
            for cookie in jar:
                if getattr(cookie, "name", "") == "_pinterest_sess":
                    cookie_val = str(getattr(cookie, "value", "")).strip()
                    if cookie_val:
                        break

            if cookie_val:
                attempts.append(
                    {
                        "browser": browser,
                        "label": label,
                        "ok": True,
                        "error": "",
                    }
                )
                return {
                    "session": cookie_val,
                    "source": browser,
                    "authenticated": False,
                    "status": "cookie_loaded",
                    "attempts": attempts,
                }

            attempts.append(
                {
                    "browser": browser,
                    "label": label,
                    "ok": False,
                    "error": "cookie_not_found",
                }
            )
        except Exception as exc:
            attempts.append(
                {
                    "browser": browser,
                    "label": label,
                    "ok": False,
                    "error": _err_text(exc),
                }
            )

    return {
        "session": "",
        "source": None,
        "authenticated": False,
        "attempts": attempts,
    }

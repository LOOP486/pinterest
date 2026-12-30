from __future__ import annotations

from typing import Any, Dict, List, Optional

BROWSER_SPECS = [
    ("edge", "Microsoft Edge", "edge"),
    ("chrome", "Google Chrome", "chrome"),
    ("firefox", "Mozilla Firefox", "firefox"),
    ("brave", "Brave", "brave"),
    ("chromium", "Chromium", "chromium"),
]


def _err_text(exc: Exception) -> str:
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

    for browser, label, fn_name in BROWSER_SPECS:
        fn = getattr(browser_cookie3, fn_name, None)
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
                    "authenticated": True,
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

"""Use a dedicated browser profile. The browser owns and sends its session."""

import asyncio
import os
from pathlib import Path
from urllib.parse import unquote, urlsplit

import httpx
from playwright.async_api import BrowserContext, Error, Playwright, async_playwright

from .config import DATA_DIR

SITE = "https://www.pinterest.com"
PROFILE = DATA_DIR / "browser_profile" / "pinterest_login"

_lock = asyncio.Lock()
_playwright: Playwright | None = None
_context: BrowserContext | None = None
_visible = False


def is_configured() -> bool:
    return _context is not None or (PROFILE / "Local State").is_file()


def _proxy() -> dict[str, str] | None:
    value = os.getenv("HTTPS_PROXY") or os.getenv("https_proxy")
    if not value:
        return None
    parsed = urlsplit(value)
    if not parsed.hostname:
        return None
    server = parsed.hostname if ":" not in parsed.hostname else f"[{parsed.hostname}]"
    if parsed.port:
        server += f":{parsed.port}"
    proxy = {"server": f"{parsed.scheme or 'http'}://{server}"}
    if parsed.username:
        proxy.update(username=unquote(parsed.username), password=unquote(parsed.password or ""))
    return proxy


def _forget(closed: BrowserContext) -> None:
    global _context
    if _context is closed:
        _context = None


async def _get_context(visible: bool = False) -> BrowserContext:
    global _playwright, _context, _visible
    async with _lock:
        if _context is not None:
            if not visible or _visible:
                return _context
            await _context.close()
            _context = None
        if _playwright is None:
            _playwright = await async_playwright().start()
        proxy = _proxy()
        options = {"headless": not visible, "timeout": 10_000, "accept_downloads": False}
        if proxy:
            options["proxy"] = proxy
        channels = ("msedge", "chrome", None) if os.name == "nt" else ("chrome", "msedge", None)
        for channel in channels:
            try:
                _context = await _playwright.chromium.launch_persistent_context(
                    Path(PROFILE), channel=channel, **options
                )
                break
            except Error as exc:
                if "doesn't exist" not in str(exc) and "not found" not in str(exc):
                    raise
        if _context is None:
            raise RuntimeError("请先安装 Chrome 或 Microsoft Edge，再点击 Pinterest 登录。")
        _visible = visible
        _context.on("close", _forget)
        return _context


async def open_login() -> None:
    context = await _get_context(visible=True)
    page = next((tab for tab in context.pages if tab.url.startswith(SITE + "/")), None)
    if page is None:
        page = context.pages[0] if context.pages else await context.new_page()
    await page.bring_to_front()
    if not page.url.startswith(SITE + "/login"):
        await page.goto(SITE + "/login/", wait_until="commit", timeout=20_000)


async def get(url: str, *, headers: dict, params: dict | None = None) -> httpx.Response:
    target = urlsplit(url)
    if target.scheme != "https" or target.netloc != "www.pinterest.com":
        raise ValueError("Pinterest 请求地址无效。")
    context = await _get_context()
    response = await context.request.get(
        url, params=params, headers={
            key: value for key, value in headers.items() if key.lower() != "user-agent"
        }, timeout=12_000, max_redirects=0,
    )
    try:
        return httpx.Response(response.status, content=await response.body())
    finally:
        await response.dispose()


async def close() -> None:
    global _context, _playwright
    try:
        if _context is not None:
            await _context.close()
    finally:
        _context = None
        if _playwright is not None:
            await _playwright.stop()
            _playwright = None

from __future__ import annotations

import asyncio

import hashlib
import json
import re
import time
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import quote

import httpx

from .base import ImageResult, SearchAdapter
from ..runtime_status import (
    STATUS_AUTH_FAILED,
    STATUS_AUTH_OK,
    STATUS_COOKIE_EXPIRED,
    STATUS_COOKIE_MISSING,
    STATUS_DISABLED,
    STATUS_ENV_MISSING,
    STATUS_NETWORK_ERROR,
    STATUS_NOT_CONFIGURED,
    STATUS_PARSER_ERROR,
    STATUS_RATE_LIMITED,
    get_pinterest_status,
    update_pinterest_status,
)

UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36"
)
SEARCH_ENDPOINT = "https://www.pinterest.com/resource/BaseSearchResource/get/"
RELATED_ENDPOINT = "https://www.pinterest.com/resource/RelatedPinFeedResource/get/"
SESSION_ENDPOINT = "https://www.pinterest.com/resource/UserSessionResource/get/"


def _cookies() -> dict:
    from .. import config

    if config.PINTEREST_SESS:
        return {"_pinterest_sess": config.PINTEREST_SESS, "_auth": "1"}
    return {}


def _headers(referer: str) -> dict:
    return {
        "User-Agent": UA,
        "Accept": "application/json, text/javascript, */*; q=0.01",
        "Accept-Language": "en-US,en;q=0.9",
        "X-Requested-With": "XMLHttpRequest",
        "X-APP-VERSION": "31461e0",
        "X-Pinterest-AppState": "active",
        "X-Pinterest-PWS-Handler": "www/[username].js",
        "Referer": referer,
    }


def _html_headers(referer: str) -> dict:
    return {
        "User-Agent": UA,
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        "Accept-Language": "en-US,en;q=0.9",
        "Referer": referer,
    }


def _now_utc() -> datetime:
    return datetime.now(timezone.utc)


def _age_seconds(iso_text: Optional[str]) -> float:
    if not iso_text:
        return 1e12
    try:
        return max(0.0, (_now_utc() - datetime.fromisoformat(iso_text)).total_seconds())
    except Exception:
        return 1e12


def _classify_http_status(status_code: int) -> Tuple[str, str, str]:
    if 300 <= status_code < 400 or status_code in (401, 403):
        return (
            STATUS_COOKIE_EXPIRED,
            "auth_http_" + str(status_code),
            "Pinterest 拒绝了当前登录态，请在可见的专用登录窗口重新登录或完成验证。",
        )
    if status_code == 429:
        return (
            STATUS_RATE_LIMITED,
            "rate_limited",
            "Pinterest 返回 429，请稍后再试。",
        )
    if status_code >= 500:
        return (
            STATUS_NETWORK_ERROR,
            "server_http_" + str(status_code),
            "Pinterest 服务端暂时不可用。",
        )
    if status_code >= 400:
        return (
            STATUS_AUTH_FAILED,
            "http_" + str(status_code),
            f"Pinterest 返回 HTTP {status_code}。",
        )
    return STATUS_AUTH_OK, "", "Pinterest 请求成功。"


def _parse_results(items: list, fallback_title: str = "") -> List[ImageResult]:
    out: List[ImageResult] = []
    for r in items:
        if not isinstance(r, dict):
            continue
        if r.get("is_promoted") or r.get("ad_destination_url"):
            continue
        images = r.get("images") or {}
        orig = images.get("orig") or images.get("736x") or {}
        thumb = images.get("236x") or images.get("170x") or orig
        img_url = orig.get("url") or ""
        if not img_url:
            continue
        pin_id = str(r.get("id") or hashlib.md5(img_url.encode()).hexdigest()[:12])
        title = (
            r.get("grid_title")
            or r.get("description")
            or r.get("title")
            or fallback_title
        )
        page_url = (
            f"https://www.pinterest.com/pin/{pin_id}/" if pin_id.isdigit() else ""
        )
        out.append(
            ImageResult(
                source="pinterest",
                source_id=pin_id,
                title=(title or fallback_title).strip()[:120],
                page_url=page_url,
                thumb_url=thumb.get("url") or img_url,
                image_url=img_url,
                width=int(orig.get("width") or 0),
                height=int(orig.get("height") or 0),
            )
        )
    return out


def _walk_pins(obj, out: list, exclude_id: Optional[str], seen: set) -> None:
    if isinstance(obj, dict):
        pid = obj.get("id")
        imgs = obj.get("images")
        if (
            isinstance(pid, str)
            and isinstance(imgs, dict)
            and ("orig" in imgs or "736x" in imgs or "474x" in imgs or "236x" in imgs)
        ):
            if pid != exclude_id and pid not in seen:
                seen.add(pid)
                out.append(obj)
        for v in obj.values():
            _walk_pins(v, out, exclude_id, seen)
    elif isinstance(obj, list):
        for v in obj:
            _walk_pins(v, out, exclude_id, seen)


def _network_error(exc: Exception) -> Tuple[str, str, str]:
    if isinstance(exc, (httpx.TimeoutException,)):
        return STATUS_NETWORK_ERROR, "timeout", "Pinterest 请求超时。"
    if isinstance(exc, (httpx.RequestError,)):
        return STATUS_NETWORK_ERROR, "request_error", "Pinterest 网络连接失败。"
    return STATUS_NETWORK_ERROR, type(exc).__name__, "Pinterest 请求失败。"


def _requires_login(data: dict) -> bool:
    if not isinstance(data, dict):
        return True
    rr = data.get("resource_response") or {}
    context = data.get("client_context") or {}
    if not isinstance(rr, dict) or not isinstance(context, dict):
        return True
    markers = (
        "challenge",
        "captcha",
        "login_required",
        "requires_login",
        "challenge_url",
        "needs_captcha",
        "captcha_required",
        "requires_captcha",
        "requires_verification",
    )
    payload = rr.get("data")
    return (
        context.get("is_authenticated") is False
        or bool(rr.get("error"))
        or bool(data.get("error"))
        or rr.get("status") == "failure"
        or any(
            obj.get(key)
            for obj in (data, rr, context, payload)
            if isinstance(obj, dict)
            for key in markers
        )
    )


class PinterestAdapter(SearchAdapter):
    name = "pinterest"

    # A refusal stops all remaining queries on this adapter, including queued ones.
    def __init__(self):
        self._lock = asyncio.Lock()
        self._stopped = None

    def _stop(self, status: str, code: str, message: str):
        update_pinterest_status(
            status=status,
            authenticated=False,
            message=message,
            error_code=code,
            checked=True,
        )
        self._stopped = dict(
            status=status, error_code=code, message=message, skipped=True
        )
        return [], self._stopped

    def _base_unavailable_diag(self) -> Dict[str, Any]:
        from .. import config

        if not config.PINTEREST_ENABLED:
            return {
                "status": STATUS_DISABLED,
                "error_code": "disabled",
                "message": "Pinterest 图源已禁用。",
                "http_status": None,
                "result_count": 0,
                "skipped": True,
            }
        pin = get_pinterest_status()
        status = pin.get("status") or STATUS_NOT_CONFIGURED
        if not config.PINTEREST_SESS:
            if status not in {
                STATUS_ENV_MISSING,
                STATUS_COOKIE_MISSING,
                STATUS_NOT_CONFIGURED,
            }:
                status = STATUS_COOKIE_MISSING
            return {
                "status": status,
                "error_code": "cookie_missing",
                "message": str(pin.get("message") or "未读取到 PINTEREST_SESS。"),
                "http_status": None,
                "result_count": 0,
                "skipped": True,
            }
        return {
            "status": status,
            "error_code": "",
            "message": str(pin.get("message") or ""),
            "http_status": None,
            "result_count": int(pin.get("last_result_count") or 0),
            "skipped": False,
        }

    async def probe_auth(
        self, force: bool = False, max_age_sec: int = 180
    ) -> Dict[str, Any]:
        from .. import config

        if not config.PINTEREST_ENABLED:
            return update_pinterest_status(
                status=STATUS_DISABLED,
                message="Pinterest 图源已禁用。",
                authenticated=False,
                error_code="disabled",
                checked=True,
            )

        if not config.PINTEREST_SESS:
            pin = get_pinterest_status()
            status = pin.get("status") or STATUS_NOT_CONFIGURED
            if status not in {STATUS_ENV_MISSING, STATUS_COOKIE_MISSING}:
                status = STATUS_COOKIE_MISSING
            return update_pinterest_status(
                status=status,
                message=str(pin.get("message") or "缺少 PINTEREST_SESS。"),
                authenticated=False,
                error_code="cookie_missing",
                checked=True,
            )

        previous = get_pinterest_status()
        if not force:
            age = _age_seconds(previous.get("last_checked_at"))
            cached_status = str(previous.get("status") or "")
            if age <= max_age_sec and cached_status in {
                STATUS_AUTH_OK,
                STATUS_AUTH_FAILED,
                STATUS_COOKIE_EXPIRED,
                STATUS_NETWORK_ERROR,
                STATUS_PARSER_ERROR,
                STATUS_RATE_LIMITED,
            }:
                return previous

        started = time.perf_counter()
        params = {
            "source_url": "/",
            "data": json.dumps({"options": {}, "context": {}}, separators=(",", ":")),
        }
        try:
            async with httpx.AsyncClient(
                timeout=httpx.Timeout(connect=5.0, read=8.0, write=5.0, pool=5.0),
                headers=_headers("https://www.pinterest.com/"),
                cookies=_cookies(),
                follow_redirects=False,
            ) as client:
                resp = await client.get(SESSION_ENDPOINT, params=params)
            elapsed = int((time.perf_counter() - started) * 1000)
            if resp.status_code != 200:
                status, error_code, message = _classify_http_status(resp.status_code)
                return update_pinterest_status(
                    status=status,
                    authenticated=(status == STATUS_AUTH_OK),
                    message=message,
                    error_code=error_code,
                    http_status=resp.status_code,
                    duration_ms=elapsed,
                    checked=True,
                )

            try:
                data = resp.json()
            except Exception as exc:
                return update_pinterest_status(
                    status=STATUS_PARSER_ERROR,
                    authenticated=False,
                    message="Pinterest 会话接口返回异常 JSON。",
                    error_code=type(exc).__name__,
                    error_text=type(exc).__name__,
                    http_status=resp.status_code,
                    duration_ms=elapsed,
                    checked=True,
                )

            if _requires_login(data):
                return update_pinterest_status(
                    status=STATUS_AUTH_FAILED,
                    authenticated=False,
                    message="请在专用登录窗口重新登录或完成验证。",
                    error_code="login_required",
                    checked=True,
                )
            payload = (data.get("resource_response") or {}).get("data")
            user: Dict[str, Any] = {}
            if isinstance(payload, dict):
                if isinstance(payload.get("user"), dict):
                    user = payload.get("user") or {}
                else:
                    user = payload
            user_id = str(
                user.get("id")
                or user.get("user_id")
                or user.get("username")
                or user.get("full_name")
                or ""
            ).strip()
            if user_id:
                return update_pinterest_status(
                    status=STATUS_AUTH_OK,
                    authenticated=True,
                    message="Pinterest 登录态有效。",
                    error_code="",
                    error_text="",
                    http_status=resp.status_code,
                    duration_ms=elapsed,
                    checked=True,
                )

            return update_pinterest_status(
                status=STATUS_AUTH_FAILED,
                authenticated=False,
                message="读取到 PINTEREST_SESS，但 Pinterest 未确认登录态。",
                error_code="session_missing_user",
                error_text="session_missing_user",
                http_status=resp.status_code,
                duration_ms=elapsed,
                checked=True,
            )
        except Exception as exc:
            status, error_code, message = _network_error(exc)
            return update_pinterest_status(
                status=status,
                authenticated=False,
                message=message,
                error_code=error_code,
                error_text=type(exc).__name__,
                duration_ms=int((time.perf_counter() - started) * 1000),
                checked=True,
            )

    async def search(self, query: str, limit: int = 5) -> List[ImageResult]:
        items, _diag = await self.search_with_diagnostics(query=query, limit=limit)
        return items

    async def search_with_diagnostics(
        self, query: str, limit: int = 5
    ) -> Tuple[List[ImageResult], Dict[str, Any]]:
        async with self._lock:
            if self._stopped:
                return [], self._stopped
            items, diag = await self._search_once(query, limit)
            if diag["status"] != STATUS_AUTH_OK:
                self._stop(diag["status"], diag["error_code"], diag["message"])
            return items, diag

    async def _search_once(self, query: str, limit: int):
        unavailable = self._base_unavailable_diag()
        if unavailable.get("skipped"):
            return [], unavailable

        options = {
            "options": {
                "query": query,
                "scope": "pins",
                "page_size": max(limit * 2, 12),
            },
            "context": {},
        }
        params = {
            "source_url": f"/search/pins/?q={quote(query)}",
            "data": json.dumps(options, separators=(",", ":")),
        }
        started = time.perf_counter()
        try:
            async with httpx.AsyncClient(
                timeout=httpx.Timeout(connect=5.0, read=12.0, write=8.0, pool=5.0),
                headers=_headers(
                    f"https://www.pinterest.com/search/pins/?q={quote(query)}"
                ),
                cookies=_cookies(),
                follow_redirects=False,
            ) as client:
                resp = await client.get(SEARCH_ENDPOINT, params=params)
            elapsed = int((time.perf_counter() - started) * 1000)
            if resp.status_code != 200:
                status, error_code, message = _classify_http_status(resp.status_code)
                return [], {
                    "status": status,
                    "error_code": error_code,
                    "message": message,
                    "http_status": resp.status_code,
                    "result_count": 0,
                    "duration_ms": elapsed,
                    "skipped": False,
                }
            try:
                data = resp.json()
            except Exception as exc:
                return [], {
                    "status": STATUS_PARSER_ERROR,
                    "error_code": type(exc).__name__,
                    "message": "Pinterest 搜索结果解析失败。",
                    "http_status": resp.status_code,
                    "result_count": 0,
                    "duration_ms": elapsed,
                    "skipped": False,
                }
        except Exception as exc:
            status, error_code, message = _network_error(exc)
            return [], {
                "status": status,
                "error_code": error_code,
                "message": message,
                "http_status": None,
                "result_count": 0,
                "duration_ms": int((time.perf_counter() - started) * 1000),
                "skipped": False,
            }

        if _requires_login(data):
            return self._stop(
                STATUS_AUTH_FAILED, "login_required", "请在专用登录窗口检查登录与验证。"
            )
        payload = (data.get("resource_response") or {}).get("data")
        if not isinstance(payload, dict) or not isinstance(
            payload.get("results"), list
        ):
            return self._stop(
                STATUS_AUTH_FAILED, "login_required", "请在专用登录窗口检查登录与验证。"
            )
        results = payload["results"]
        parsed = _parse_results(results, fallback_title=query)[:limit]
        return parsed, {
            "status": STATUS_AUTH_OK,
            "error_code": "",
            "message": "Pinterest 搜索成功。",
            "http_status": 200,
            "result_count": len(parsed),
            "duration_ms": int((time.perf_counter() - started) * 1000),
            "skipped": False,
        }

    async def related(
        self,
        pin_id: str,
        limit: int = 12,
        fallback_query: str = "",
    ) -> List[ImageResult]:
        async with self._lock:
            if not pin_id or self._stopped:
                return []
            api_hits = await self._related_via_api(pin_id, limit)
            if api_hits or self._stopped:
                return api_hits
            return await self._related_via_html(pin_id, limit)

    async def _related_via_api(self, pin_id: str, limit: int) -> List[ImageResult]:
        options = {
            "options": {
                "pin": str(pin_id),
                "add_vase_short_pins": False,
                "context_pin_ids": [],
                "page_size": max(limit * 2, 25),
                "prepend": False,
                "source": "deep_linking",
            },
            "context": {},
        }
        params = {
            "source_url": f"/pin/{pin_id}/",
            "data": json.dumps(options, separators=(",", ":")),
        }
        try:
            async with httpx.AsyncClient(
                timeout=httpx.Timeout(connect=5.0, read=10.0, write=8.0, pool=5.0),
                headers=_headers(f"https://www.pinterest.com/pin/{pin_id}/"),
                cookies=_cookies(),
                follow_redirects=False,
            ) as client:
                resp = await client.get(RELATED_ENDPOINT, params=params)
            if resp.status_code != 200:
                self._stop(*_classify_http_status(resp.status_code))
                return []
            data = resp.json()
            if (
                _requires_login(data)
                or (data.get("resource_response") or {}).get("data") is None
            ):
                self._stop(
                    STATUS_AUTH_FAILED,
                    "login_required",
                    "请在专用登录窗口检查登录与验证。",
                )
                return []
        except Exception as exc:
            self._stop(*_network_error(exc))
            return []

        rr = data.get("resource_response") or {}
        d = rr.get("data")
        if isinstance(d, list):
            results = d
        elif isinstance(d, dict):
            results = d.get("results") or []
        else:
            results = []
        return _parse_results(results, fallback_title="")[:limit]

    async def _related_via_html(self, pin_id: str, limit: int) -> List[ImageResult]:
        url = f"https://www.pinterest.com/pin/{pin_id}/"
        try:
            async with httpx.AsyncClient(
                timeout=httpx.Timeout(connect=5.0, read=12.0, write=8.0, pool=5.0),
                headers=_html_headers("https://www.pinterest.com/"),
                cookies=_cookies(),
                follow_redirects=False,
            ) as client:
                resp = await client.get(url)
            if resp.status_code != 200:
                self._stop(*_classify_http_status(resp.status_code))
                return []
            html = resp.text
        except Exception as exc:
            self._stop(*_network_error(exc))
            return []

        m = re.search(
            r'<script[^>]+id="__PWS_DATA__"[^>]*>(.+?)</script>',
            html,
            re.DOTALL,
        )
        if not m:
            self._stop(
                STATUS_PARSER_ERROR,
                "unexpected_html",
                "请在专用登录窗口检查登录与验证。",
            )
            return []
        try:
            blob = json.loads(m.group(1))
            if not isinstance(blob, dict) or _requires_login(blob):
                raise ValueError()
        except (ValueError, AttributeError):
            self._stop(
                STATUS_PARSER_ERROR,
                "unexpected_html",
                "请在专用登录窗口检查登录与验证。",
            )
            return []

        pins: list = []
        seen: set = set()
        _walk_pins(blob, pins, exclude_id=str(pin_id), seen=seen)
        return _parse_results(pins, fallback_title="")[:limit]

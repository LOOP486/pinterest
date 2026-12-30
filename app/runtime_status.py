from __future__ import annotations

from copy import deepcopy
from datetime import datetime, timezone
from threading import RLock
from typing import Any, Dict, Optional

STATUS_NOT_CONFIGURED = "not_configured"
STATUS_ENV_MISSING = "env_missing"
STATUS_COOKIE_MISSING = "cookie_missing"
STATUS_COOKIE_LOADED = "cookie_loaded"
STATUS_AUTH_OK = "auth_ok"
STATUS_AUTH_FAILED = "auth_failed"
STATUS_UNAUTHENTICATED = "unauthenticated"
STATUS_ENDPOINT_CHANGED = "endpoint_changed"
ENDPOINT_CHANGED_MESSAGE = "Pinterest 接口返回 404，可能是接口路径已变化。"
STATUS_COOKIE_EXPIRED = "cookie_expired"
STATUS_NETWORK_ERROR = "network_error"
STATUS_PARSER_ERROR = "parser_error"
STATUS_RATE_LIMITED = "rate_limited"
STATUS_DISABLED = "disabled"

STATUS_READY = "ready"
STATUS_SKIPPED = "skipped"

_LOCK = RLock()
_STATE: Dict[str, Any] = {
    "pinterest": {},
    "sources": {},
}


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def mask_secret(secret: str) -> str:
    value = (secret or "").strip()
    if not value:
        return ""
    if len(value) <= 8:
        return "*" * len(value)
    middle = "*" * (len(value) - 8)
    return f"{value[:4]}{middle}{value[-4:]}"


def _base_message_for_status(status: str) -> str:
    mapping = {
        STATUS_NOT_CONFIGURED: "Pinterest 未配置，已跳过该图源。",
        STATUS_ENV_MISSING: "未检测到 .env，Pinterest 以未配置状态运行。",
        STATUS_COOKIE_MISSING: ".env 中缺少 PINTEREST_SESS，Pinterest 未启用。",
        STATUS_COOKIE_LOADED: "已读取 Pinterest Cookie，等待连通性验证。",
        STATUS_AUTH_OK: "Pinterest 登录态有效。",
        STATUS_AUTH_FAILED: "请检查 Pinterest 登录或验证要求。",
        STATUS_UNAUTHENTICATED: "Pinterest 尚未登录。",
        STATUS_ENDPOINT_CHANGED: ENDPOINT_CHANGED_MESSAGE,
        STATUS_COOKIE_EXPIRED: "Pinterest Cookie 可能已过期。",
        STATUS_NETWORK_ERROR: "Pinterest 网络请求失败。",
        STATUS_PARSER_ERROR: "Pinterest 返回结构解析失败。",
        STATUS_RATE_LIMITED: "Pinterest 请求被限制（429）。",
        STATUS_DISABLED: "Pinterest 图源已禁用。",
    }
    return mapping.get(status, "Pinterest 状态未知。")


def initialize_pinterest_status(
    *,
    env_exists: bool,
    enabled: bool,
    cookie_value: str,
    source: Optional[str],
    attempts: list,
) -> Dict[str, Any]:
    cookie_present = bool((cookie_value or "").strip())
    if not enabled:
        status = STATUS_DISABLED
    elif not env_exists:
        status = STATUS_ENV_MISSING
    elif not cookie_present:
        status = STATUS_COOKIE_MISSING
    else:
        status = STATUS_COOKIE_LOADED

    payload: Dict[str, Any] = {
        "enabled": bool(enabled),
        "authenticated": False,
        "status": status,
        "source": source,
        "message": _base_message_for_status(status),
        "attempts": [dict(item) for item in (attempts or [])],
        "env_exists": bool(env_exists),
        "cookie_present": cookie_present,
        "cookie_masked": "",
        "last_error_code": "",
        "last_error": "",
        "last_http_status": None,
        "last_result_count": 0,
        "last_query": "",
        "last_checked_at": None,
        "last_updated_at": _now_iso(),
        "last_duration_ms": None,
    }
    with _LOCK:
        _STATE["pinterest"] = payload
    return deepcopy(payload)


def update_pinterest_status(
    *,
    status: str,
    message: Optional[str] = None,
    authenticated: Optional[bool] = None,
    source: Optional[str] = None,
    error_code: Optional[str] = None,
    error_text: Optional[str] = None,
    http_status: Optional[int] = None,
    result_count: Optional[int] = None,
    query: Optional[str] = None,
    duration_ms: Optional[int] = None,
    checked: bool = False,
) -> Dict[str, Any]:
    with _LOCK:
        pin = dict(_STATE.get("pinterest") or {})
        pin["status"] = status
        pin["message"] = message or _base_message_for_status(status)
        if authenticated is None:
            pin["authenticated"] = status == STATUS_AUTH_OK
        else:
            pin["authenticated"] = bool(authenticated)
        if source is not None:
            pin["source"] = source
        if error_code is not None:
            pin["last_error_code"] = str(error_code or "")
        if error_text is not None:
            pin["last_error"] = str(error_text or "")
        if http_status is not None:
            pin["last_http_status"] = int(http_status)
        if result_count is not None:
            pin["last_result_count"] = int(result_count)
        if query is not None:
            pin["last_query"] = str(query or "")
        if duration_ms is not None:
            pin["last_duration_ms"] = int(duration_ms)
        now = _now_iso()
        pin["last_updated_at"] = now
        if checked:
            pin["last_checked_at"] = now
        _STATE["pinterest"] = pin
        return deepcopy(pin)


def get_pinterest_status() -> Dict[str, Any]:
    with _LOCK:
        return deepcopy(_STATE.get("pinterest") or {})


def get_source_statuses() -> Dict[str, Any]:
    with _LOCK:
        return deepcopy(_STATE.get("sources") or {})


def update_source_status(
    source: str,
    *,
    enabled: Optional[bool] = None,
    status: Optional[str] = None,
    message: Optional[str] = None,
    error_code: Optional[str] = None,
    error_text: Optional[str] = None,
    result_count: Optional[int] = None,
    duration_ms: Optional[int] = None,
    skipped: Optional[bool] = None,
) -> Dict[str, Any]:
    key = (source or "unknown").strip().lower() or "unknown"
    with _LOCK:
        source_map = dict(_STATE.get("sources") or {})
        row = dict(source_map.get(key) or {})
        if "name" not in row:
            row["name"] = key
        if enabled is not None:
            row["enabled"] = bool(enabled)
        if status is not None:
            row["status"] = status
        if message is not None:
            row["message"] = message
        if error_code is not None:
            row["last_error_code"] = str(error_code or "")
        if error_text is not None:
            row["last_error"] = str(error_text or "")
        if result_count is not None:
            row["last_result_count"] = int(result_count)
        if duration_ms is not None:
            row["last_duration_ms"] = int(duration_ms)
        if skipped is not None:
            row["skipped"] = bool(skipped)
        row["last_updated_at"] = _now_iso()
        source_map[key] = row
        _STATE["sources"] = source_map
        return deepcopy(row)


def mark_source_ready(source: str, *, enabled: bool = True, message: str = "") -> Dict[str, Any]:
    return update_source_status(
        source,
        enabled=enabled,
        status=STATUS_READY,
        message=message or "图源可用。",
        skipped=False,
    )


def mark_source_skipped(
    source: str,
    *,
    message: str,
    error_code: str = "",
    status: str = STATUS_SKIPPED,
) -> Dict[str, Any]:
    return update_source_status(
        source,
        enabled=False,
        status=status,
        message=message,
        error_code=error_code,
        skipped=True,
    )


def get_runtime_snapshot() -> Dict[str, Any]:
    with _LOCK:
        return deepcopy(_STATE)


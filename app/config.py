import os
from pathlib import Path
from typing import Dict, List, Optional

from .runtime_status import (
    STATUS_AUTH_OK,
    STATUS_COOKIE_LOADED,
    STATUS_DISABLED,
    STATUS_COOKIE_MISSING,
    get_runtime_snapshot,
    initialize_pinterest_status,
    update_source_status,
)

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = Path(os.getenv("REFERENCE_BOARD_DATA_DIR") or BASE_DIR / "data").resolve()
IMAGE_DIR = DATA_DIR / "images"
LIBRARY_DIR = DATA_DIR / "library"
EXPORT_DIR = DATA_DIR / "exports"
DB_PATH = DATA_DIR / "refboard.db"

SUPPORTED_AI_PROVIDERS = {
    "deepseek": {
        "label": "DeepSeek",
        "key_env": "DEEPSEEK_API_KEY",
        "model_env": "DEEPSEEK_MODEL",
    },
    "claude": {
        "label": "Claude",
        "key_env": "CLAUDE_API_KEY",
        "model_env": "CLAUDE_MODEL",
    },
    "openai": {
        "label": "GPT / OpenAI",
        "key_env": "OPENAI_API_KEY",
        "model_env": "OPENAI_MODEL",
    },
}
DEFAULT_AI_MODELS = {
    "deepseek": "deepseek-chat",
    "claude": "claude-3-5-haiku-latest",
    "openai": "gpt-4.1-mini",
}


def _env_truthy(name: str, default: str = "0") -> bool:
    value = os.getenv(name, default).strip().lower()
    return value in {"1", "true", "yes", "on"}


def _read_dotenv_values() -> Dict[str, str]:
    env_file = BASE_DIR / ".env"
    if not env_file.exists():
        return {}
    values: Dict[str, str] = {}
    for raw in env_file.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, val = line.split("=", 1)
        key = key.strip()
        val = val.strip().strip('"').strip("'")
        if key:
            values[key] = val
    return values


def _load_dotenv() -> bool:
    values = _read_dotenv_values()
    if not values and not (BASE_DIR / ".env").exists():
        return False
    for key, val in values.items():
        # Respect explicit non-empty process env values, but let local
        # .env override missing/empty shell values.
        if key not in os.environ or not str(os.environ.get(key, "")).strip():
            os.environ[key] = val
    return True


ENV_FILE_EXISTS = _load_dotenv()

for d in (DATA_DIR, IMAGE_DIR, LIBRARY_DIR, EXPORT_DIR):
    d.mkdir(parents=True, exist_ok=True)

DEEPSEEK_API_KEY = os.getenv("DEEPSEEK_API_KEY", "").strip()
DEEPSEEK_MODEL = os.getenv("DEEPSEEK_MODEL", "deepseek-chat").strip()
DEEPSEEK_SKIP = os.getenv("DEEPSEEK_SKIP", "").strip().lower() in {
    "1",
    "true",
    "yes",
    "on",
}
CLAUDE_API_KEY = os.getenv("CLAUDE_API_KEY", "").strip()
CLAUDE_MODEL = os.getenv("CLAUDE_MODEL", DEFAULT_AI_MODELS["claude"]).strip()
OPENAI_API_KEY = os.getenv("OPENAI_API_KEY", "").strip()
OPENAI_MODEL = os.getenv("OPENAI_MODEL", DEFAULT_AI_MODELS["openai"]).strip()
AI_PROVIDER = os.getenv("AI_PROVIDER", "deepseek").strip().lower() or "deepseek"
if AI_PROVIDER == "gpt":
    AI_PROVIDER = "openai"
if AI_PROVIDER not in SUPPORTED_AI_PROVIDERS:
    AI_PROVIDER = "deepseek"
AI_API_KEY = ""
AI_MODEL = ""
PEXELS_API_KEY = os.getenv("PEXELS_API_KEY", "").strip()
PIXABAY_API_KEY = os.getenv("PIXABAY_API_KEY", "").strip()
ENABLE_LOCAL_SOURCE = _env_truthy("ENABLE_LOCAL_SOURCE", "1")
ENABLE_DUCKDUCKGO_SOURCE = _env_truthy("ENABLE_DUCKDUCKGO_SOURCE", "0")
ENABLE_PEXELS_SOURCE = _env_truthy("ENABLE_PEXELS_SOURCE", "0")
ENABLE_PIXABAY_SOURCE = _env_truthy("ENABLE_PIXABAY_SOURCE", "0")
PINTEREST_ENABLED = _env_truthy("PINTEREST_ENABLED", "1")
PINTEREST_SESS = os.getenv("PINTEREST_SESS", "").strip()


def _resolve_ai_runtime() -> None:
    global AI_API_KEY, AI_MODEL

    provider_meta = SUPPORTED_AI_PROVIDERS.get(AI_PROVIDER, SUPPORTED_AI_PROVIDERS["deepseek"])
    default_model = DEFAULT_AI_MODELS.get(AI_PROVIDER, DEFAULT_AI_MODELS["deepseek"])
    AI_API_KEY = os.getenv(provider_meta["key_env"], "").strip()
    AI_MODEL = os.getenv(provider_meta["model_env"], default_model).strip() or default_model


_resolve_ai_runtime()


PINTEREST_AUTH_ATTEMPTS: List[Dict[str, object]] = []
PINTEREST_AUTH_SOURCE: Optional[str] = None
if not PINTEREST_ENABLED:
    PINTEREST_AUTH_SOURCE = "disabled"
elif PINTEREST_SESS:
    PINTEREST_AUTH_SOURCE = "env"

pin_bootstrap = initialize_pinterest_status(
    env_exists=ENV_FILE_EXISTS,
    enabled=PINTEREST_ENABLED,
    cookie_value=PINTEREST_SESS,
    source=PINTEREST_AUTH_SOURCE,
    attempts=PINTEREST_AUTH_ATTEMPTS,
)
# Source baseline (search phase will refresh these with runtime counts).
update_source_status(
    "local",
    enabled=ENABLE_LOCAL_SOURCE,
    status="ready" if ENABLE_LOCAL_SOURCE else STATUS_DISABLED,
    message="Local source enabled." if ENABLE_LOCAL_SOURCE else "Local source disabled.",
    skipped=not ENABLE_LOCAL_SOURCE,
)
update_source_status(
    "pinterest",
    enabled=(pin_bootstrap.get("status") in {STATUS_AUTH_OK, STATUS_COOKIE_LOADED}),
    status=str(pin_bootstrap.get("status") or "unknown"),
    message=str(pin_bootstrap.get("message") or ""),
    skipped=(pin_bootstrap.get("status") != STATUS_AUTH_OK),
)
update_source_status(
    "duckduckgo",
    enabled=ENABLE_DUCKDUCKGO_SOURCE,
    status="ready" if ENABLE_DUCKDUCKGO_SOURCE else STATUS_DISABLED,
    message=(
        "DuckDuckGo source enabled."
        if ENABLE_DUCKDUCKGO_SOURCE
        else "DuckDuckGo source disabled by default."
    ),
    skipped=not ENABLE_DUCKDUCKGO_SOURCE,
)
update_source_status(
    "pexels",
    enabled=ENABLE_PEXELS_SOURCE and bool(PEXELS_API_KEY),
    status=(
        "ready"
        if ENABLE_PEXELS_SOURCE and bool(PEXELS_API_KEY)
        else ("not_configured" if ENABLE_PEXELS_SOURCE else STATUS_DISABLED)
    ),
    message=(
        "Pexels source enabled."
        if ENABLE_PEXELS_SOURCE and bool(PEXELS_API_KEY)
        else (
            "Pexels enabled but missing API key."
            if ENABLE_PEXELS_SOURCE
            else "Pexels source disabled by default."
        )
    ),
    skipped=not (ENABLE_PEXELS_SOURCE and bool(PEXELS_API_KEY)),
)
update_source_status(
    "pixabay",
    enabled=ENABLE_PIXABAY_SOURCE and bool(PIXABAY_API_KEY),
    status=(
        "ready"
        if ENABLE_PIXABAY_SOURCE and bool(PIXABAY_API_KEY)
        else ("not_configured" if ENABLE_PIXABAY_SOURCE else STATUS_DISABLED)
    ),
    message=(
        "Pixabay source enabled."
        if ENABLE_PIXABAY_SOURCE and bool(PIXABAY_API_KEY)
        else (
            "Pixabay enabled but missing API key."
            if ENABLE_PIXABAY_SOURCE
            else "Pixabay source disabled by default."
        )
    ),
    skipped=not (ENABLE_PIXABAY_SOURCE and bool(PIXABAY_API_KEY)),
)
PINTEREST_AUTH_OK = bool(pin_bootstrap.get("authenticated"))
PINTEREST_AUTH_MESSAGE = str(pin_bootstrap.get("message") or "")

if pin_bootstrap.get("status") == STATUS_COOKIE_LOADED:
    print("[config] Pinterest: local configuration loaded; waiting for verification")

def mask_secret(value: str) -> str:
    secret = (value or "").strip()
    if not secret:
        return ""
    if len(secret) <= 8:
        return secret[:1] + ("*" * max(0, len(secret) - 2)) + secret[-1:]
    return f"{secret[:4]}{'*' * (len(secret) - 8)}{secret[-4:]}"


def _supported_ai_provider_rows() -> List[Dict[str, str]]:
    rows = []
    for key, meta in SUPPORTED_AI_PROVIDERS.items():
        rows.append(
            {
                "id": key,
                "label": str(meta["label"]),
                "default_model": DEFAULT_AI_MODELS[key],
            }
        )
    return rows


def get_ai_status() -> Dict[str, object]:
    provider = AI_PROVIDER if AI_PROVIDER in SUPPORTED_AI_PROVIDERS else "deepseek"
    meta = SUPPORTED_AI_PROVIDERS[provider]
    model_env = str(meta["model_env"])
    model = (
        globals().get(model_env, "")
        or os.getenv(model_env, "").strip()
        or DEFAULT_AI_MODELS[provider]
    )
    configured = bool(AI_API_KEY)
    raw_only = bool(DEEPSEEK_SKIP)
    local_fallback = (not raw_only) and not configured
    enabled = configured and not raw_only

    if raw_only:
        mode = "raw_only"
        status = "disabled"
        message = "AI 和本地关键词扩展已跳过，当前只使用原始输入搜索。"
    elif enabled:
        mode = "api_configured"
        status = "configured"
        message = f"AI 已配置：当前使用 {meta['label']} 扩展关键词。"
    else:
        mode = "local_fallback"
        status = "not_configured"
        message = "AI 未配置，当前使用本地关键词扩展；可点击网页端 AI 状态直接填写 API Key。"

    return {
        "provider": provider,
        "provider_label": str(meta["label"]),
        "model": model,
        "mode": mode,
        "status": status,
        "message": message,
        "configured": configured,
        "enabled": enabled,
        "local_fallback": local_fallback,
        "raw_only": raw_only,
        "masked_key": mask_secret(AI_API_KEY),
        "supported_providers": _supported_ai_provider_rows(),
    }


def get_runtime_status() -> Dict[str, object]:
    ai_status = get_ai_status()
    deepseek_enabled = AI_PROVIDER == "deepseek" and bool(DEEPSEEK_API_KEY) and not DEEPSEEK_SKIP
    snapshot = get_runtime_snapshot()
    pinterest = snapshot.get("pinterest") or {}
    sources = snapshot.get("sources") or {}
    return {
        "pinterest": pinterest,
        "ai": ai_status,
        "deepseek": {
            "enabled": deepseek_enabled,
            "local_fallback": (not DEEPSEEK_SKIP) and (not bool(DEEPSEEK_API_KEY)),
            "raw_only": DEEPSEEK_SKIP,
        },
        "sources": sources,
        "env": {
            "env_file_exists": ENV_FILE_EXISTS,
        },
    }


def _serialize_env_lines(values: Dict[str, str], original_lines: Optional[List[str]] = None) -> List[str]:
    if original_lines is None:
        original_lines = []
    remaining = {k: values[k] for k in values.keys()}
    out: List[str] = []
    for raw in original_lines:
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            out.append(raw)
            continue
        key = line.split("=", 1)[0].strip()
        if key in remaining:
            out.append(f"{key}={remaining.pop(key)}")
        else:
            out.append(raw)
    if remaining and out and out[-1].strip():
        out.append("")
    for key, value in remaining.items():
        out.append(f"{key}={value}")
    return out


def update_dotenv_values(updates: Dict[str, str]) -> None:
    env_file = BASE_DIR / ".env"
    original_lines = (
        env_file.read_text(encoding="utf-8").splitlines() if env_file.exists() else []
    )
    current = _read_dotenv_values()
    current.update({k: v for k, v in updates.items() if k})
    lines = _serialize_env_lines(current, original_lines)
    env_file.write_text("\n".join(lines).rstrip() + "\n", encoding="utf-8")


def configure_ai_provider(provider: str, api_key: str) -> Dict[str, object]:
    normalized = (provider or "").strip().lower()
    if normalized == "gpt":
        normalized = "openai"
    if normalized not in SUPPORTED_AI_PROVIDERS:
        raise ValueError("unsupported AI provider")

    key = (api_key or "").strip()
    if not key:
        raise ValueError("api_key is required")

    meta = SUPPORTED_AI_PROVIDERS[normalized]
    model_env = str(meta["model_env"])
    updates = {
        "AI_PROVIDER": normalized,
        "DEEPSEEK_SKIP": "0",
        str(meta["key_env"]): key,
        model_env: os.getenv(model_env, "").strip() or DEFAULT_AI_MODELS[normalized],
    }
    update_dotenv_values(updates)
    reload_runtime_config_from_env()
    return get_ai_status()


def reload_runtime_config_from_env() -> Dict[str, object]:
    """Reload user-editable local config without restarting the FastAPI process."""
    global ENV_FILE_EXISTS
    global DEEPSEEK_API_KEY, DEEPSEEK_MODEL, DEEPSEEK_SKIP
    global CLAUDE_API_KEY, CLAUDE_MODEL, OPENAI_API_KEY, OPENAI_MODEL
    global AI_PROVIDER
    global ENABLE_LOCAL_SOURCE, ENABLE_DUCKDUCKGO_SOURCE, ENABLE_PEXELS_SOURCE, ENABLE_PIXABAY_SOURCE
    global PEXELS_API_KEY, PIXABAY_API_KEY
    global PINTEREST_ENABLED, PINTEREST_SESS
    global PINTEREST_AUTH_SOURCE, PINTEREST_AUTH_ATTEMPTS
    global PINTEREST_AUTH_OK, PINTEREST_AUTH_MESSAGE

    env_file = BASE_DIR / ".env"
    values = _read_dotenv_values()
    ENV_FILE_EXISTS = env_file.exists()

    managed_keys = {
        "DEEPSEEK_API_KEY",
        "DEEPSEEK_MODEL",
        "DEEPSEEK_SKIP",
        "CLAUDE_API_KEY",
        "CLAUDE_MODEL",
        "OPENAI_API_KEY",
        "OPENAI_MODEL",
        "AI_PROVIDER",
        "PEXELS_API_KEY",
        "PIXABAY_API_KEY",
        "ENABLE_LOCAL_SOURCE",
        "ENABLE_DUCKDUCKGO_SOURCE",
        "ENABLE_PEXELS_SOURCE",
        "ENABLE_PIXABAY_SOURCE",
        "PINTEREST_ENABLED",
        "PINTEREST_SESS",
    }
    for key in managed_keys:
        if key in values:
            os.environ[key] = values[key]
        else:
            os.environ.pop(key, None)

    DEEPSEEK_API_KEY = os.getenv("DEEPSEEK_API_KEY", "").strip()
    DEEPSEEK_MODEL = os.getenv("DEEPSEEK_MODEL", "deepseek-chat").strip() or "deepseek-chat"
    DEEPSEEK_SKIP = os.getenv("DEEPSEEK_SKIP", "").strip().lower() in {
        "1",
        "true",
        "yes",
        "on",
    }
    CLAUDE_API_KEY = os.getenv("CLAUDE_API_KEY", "").strip()
    CLAUDE_MODEL = (
        os.getenv("CLAUDE_MODEL", DEFAULT_AI_MODELS["claude"]).strip()
        or DEFAULT_AI_MODELS["claude"]
    )
    OPENAI_API_KEY = os.getenv("OPENAI_API_KEY", "").strip()
    OPENAI_MODEL = (
        os.getenv("OPENAI_MODEL", DEFAULT_AI_MODELS["openai"]).strip()
        or DEFAULT_AI_MODELS["openai"]
    )
    AI_PROVIDER = os.getenv("AI_PROVIDER", "deepseek").strip().lower() or "deepseek"
    if AI_PROVIDER == "gpt":
        AI_PROVIDER = "openai"
    if AI_PROVIDER not in SUPPORTED_AI_PROVIDERS:
        AI_PROVIDER = "deepseek"
    _resolve_ai_runtime()
    try:
        from . import llm

        llm.sync_from_config()
    except Exception:
        pass
    PEXELS_API_KEY = os.getenv("PEXELS_API_KEY", "").strip()
    PIXABAY_API_KEY = os.getenv("PIXABAY_API_KEY", "").strip()
    ENABLE_LOCAL_SOURCE = _env_truthy("ENABLE_LOCAL_SOURCE", "1")
    ENABLE_DUCKDUCKGO_SOURCE = _env_truthy("ENABLE_DUCKDUCKGO_SOURCE", "0")
    ENABLE_PEXELS_SOURCE = _env_truthy("ENABLE_PEXELS_SOURCE", "0")
    ENABLE_PIXABAY_SOURCE = _env_truthy("ENABLE_PIXABAY_SOURCE", "0")
    PINTEREST_ENABLED = _env_truthy("PINTEREST_ENABLED", "1")
    PINTEREST_SESS = os.getenv("PINTEREST_SESS", "").strip()

    if not PINTEREST_ENABLED:
        PINTEREST_AUTH_SOURCE = "disabled"
        PINTEREST_AUTH_ATTEMPTS = [
            {"browser": "pinterest", "label": "Pinterest", "ok": False, "error": "disabled"}
        ]
    elif PINTEREST_SESS:
        PINTEREST_AUTH_SOURCE = "env"
        PINTEREST_AUTH_ATTEMPTS = [
            {"browser": "env", "label": "Environment Variable", "ok": True, "error": ""}
        ]
    else:
        PINTEREST_AUTH_SOURCE = None
        PINTEREST_AUTH_ATTEMPTS = []

    refreshed = initialize_pinterest_status(
        env_exists=ENV_FILE_EXISTS,
        enabled=PINTEREST_ENABLED,
        cookie_value=PINTEREST_SESS,
        source=PINTEREST_AUTH_SOURCE,
        attempts=PINTEREST_AUTH_ATTEMPTS,
    )
    update_source_status(
        "pinterest",
        enabled=(refreshed.get("status") in {STATUS_AUTH_OK, STATUS_COOKIE_LOADED}),
        status=str(refreshed.get("status") or STATUS_COOKIE_MISSING),
        message=str(refreshed.get("message") or ""),
        skipped=(refreshed.get("status") != STATUS_AUTH_OK),
    )
    PINTEREST_AUTH_OK = bool(refreshed.get("authenticated"))
    PINTEREST_AUTH_MESSAGE = str(refreshed.get("message") or "")
    return get_runtime_status()

CATEGORIES = ["texture", "road", "architecture", "function", "atmosphere"]
CATEGORY_LABELS = {
    "texture": "肌理",
    "road": "路网",
    "architecture": "建筑",
    "function": "业态",
    "atmosphere": "氛围",
}

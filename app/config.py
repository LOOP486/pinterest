import os
from pathlib import Path
from typing import Dict, List, Optional

from .runtime_status import (
    STATUS_DISABLED,
    get_runtime_snapshot,
    initialize_pinterest_status,
    update_source_status,
)

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = Path(os.getenv("RBF_DATA_DIR") or BASE_DIR / "data").absolute()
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


class UserError(ValueError):
    """Safe, actionable message for a local user or MCP client."""


# Defaults only. Startup and explicit refresh load the local configuration.
ENV_FILE_EXISTS = False
AI_PROVIDER = "deepseek"
DEEPSEEK_API_KEY = CLAUDE_API_KEY = OPENAI_API_KEY = AI_API_KEY = ""
AI_MODEL = DEEPSEEK_MODEL = DEFAULT_AI_MODELS["deepseek"]
CLAUDE_MODEL = DEFAULT_AI_MODELS["claude"]
OPENAI_MODEL = DEFAULT_AI_MODELS["openai"]
DEEPSEEK_SKIP = False
PEXELS_API_KEY = PIXABAY_API_KEY = PINTEREST_SESS = ""
ENABLE_LOCAL_SOURCE = PINTEREST_ENABLED = True
ENABLE_DUCKDUCKGO_SOURCE = ENABLE_PEXELS_SOURCE = ENABLE_PIXABAY_SOURCE = False


def output_root() -> Path:
    value = os.getenv("RBF_OUTPUT_ROOT") or _read_dotenv_values().get("RBF_OUTPUT_ROOT")
    root = Path(value) if value else BASE_DIR / "output" / "boards"
    if not root.is_absolute():
        raise UserError("请在本机设置绝对路径 RBF_OUTPUT_ROOT。")
    return root.resolve()


def prepare_data() -> None:
    for directory in (DATA_DIR, IMAGE_DIR, LIBRARY_DIR, EXPORT_DIR):
        directory.mkdir(parents=True, exist_ok=True)


def mask_secret(value: str) -> str:
    secret = (value or "").strip()
    if not secret:
        return ""
    if len(secret) <= 8:
        return "********"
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
        message = (
            "AI 未配置，当前使用本地关键词扩展；可点击网页端 AI 状态直接填写 API Key。"
        )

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
    deepseek_enabled = (
        AI_PROVIDER == "deepseek" and bool(DEEPSEEK_API_KEY) and not DEEPSEEK_SKIP
    )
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


def _serialize_env_lines(
    values: Dict[str, str], original_lines: Optional[List[str]] = None
) -> List[str]:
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
        # Duplicate entries must not restore an older value later in the file.
    if remaining and out and out[-1].strip():
        out.append("")
    for key, value in remaining.items():
        out.append(f"{key}={value}")
    return out


def update_dotenv_values(updates: Dict[str, str]) -> None:
    if any(not value.isprintable() for value in updates.values()):
        raise ValueError("配置值必须是单行文本。")
    env_file = BASE_DIR / ".env"
    original_lines = (
        env_file.read_text(encoding="utf-8").splitlines() if env_file.exists() else []
    )
    current = _read_dotenv_values()
    current.update({k: v for k, v in updates.items() if k})
    lines = _serialize_env_lines(current, original_lines)
    from tempfile import NamedTemporaryFile

    with NamedTemporaryFile(
        dir=BASE_DIR, prefix=".env.", mode="w", encoding="utf-8", delete=False
    ) as f:
        f.write("\n".join(lines).rstrip() + "\n")
    try:
        Path(f.name).replace(env_file)
    finally:
        Path(f.name).unlink(missing_ok=True)


def configure_ai_provider(provider: str, api_key: str) -> Dict[str, object]:
    normalized = (provider or "").strip().lower()
    if normalized == "gpt":
        normalized = "openai"
    if normalized not in SUPPORTED_AI_PROVIDERS:
        raise ValueError("unsupported AI provider")

    key = (api_key or "").strip()
    if not key or not key.isprintable():
        raise ValueError("请填写单行 API Key")

    meta = SUPPORTED_AI_PROVIDERS[normalized]
    model_env = str(meta["model_env"])
    updates = {
        "AI_PROVIDER": normalized,
        "DEEPSEEK_SKIP": "0",
        str(meta["key_env"]): key,
        model_env: globals()[model_env] or DEFAULT_AI_MODELS[normalized],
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
    global \
        ENABLE_LOCAL_SOURCE, \
        ENABLE_DUCKDUCKGO_SOURCE, \
        ENABLE_PEXELS_SOURCE, \
        ENABLE_PIXABAY_SOURCE
    global PEXELS_API_KEY, PIXABAY_API_KEY
    global PINTEREST_ENABLED, PINTEREST_SESS
    values = _read_dotenv_values()
    ENV_FILE_EXISTS = (BASE_DIR / ".env").exists()

    def get(key, default=""):
        return (os.getenv(key) or values.get(key) or default).strip()

    def enabled(key, default="0"):
        return get(key, default).lower() in {"1", "true", "yes", "on"}

    DEEPSEEK_API_KEY = get("DEEPSEEK_API_KEY")
    CLAUDE_API_KEY = get("CLAUDE_API_KEY")
    OPENAI_API_KEY = get("OPENAI_API_KEY")
    DEEPSEEK_MODEL = get("DEEPSEEK_MODEL", DEFAULT_AI_MODELS["deepseek"])
    CLAUDE_MODEL = get("CLAUDE_MODEL", DEFAULT_AI_MODELS["claude"])
    OPENAI_MODEL = get("OPENAI_MODEL", DEFAULT_AI_MODELS["openai"])
    DEEPSEEK_SKIP = enabled("DEEPSEEK_SKIP")
    AI_PROVIDER = get("AI_PROVIDER", "deepseek").lower()
    if AI_PROVIDER == "gpt":
        AI_PROVIDER = "openai"
    if AI_PROVIDER not in SUPPORTED_AI_PROVIDERS:
        AI_PROVIDER = "deepseek"
    global AI_API_KEY, AI_MODEL
    provider = SUPPORTED_AI_PROVIDERS[AI_PROVIDER]
    AI_API_KEY = globals()[provider["key_env"]]
    AI_MODEL = globals()[provider["model_env"]]
    from . import llm

    llm.sync_from_config()

    PEXELS_API_KEY = get("PEXELS_API_KEY")
    PIXABAY_API_KEY = get("PIXABAY_API_KEY")
    ENABLE_LOCAL_SOURCE = enabled("ENABLE_LOCAL_SOURCE", "1")
    ENABLE_DUCKDUCKGO_SOURCE = enabled("ENABLE_DUCKDUCKGO_SOURCE")
    ENABLE_PEXELS_SOURCE = enabled("ENABLE_PEXELS_SOURCE")
    ENABLE_PIXABAY_SOURCE = enabled("ENABLE_PIXABAY_SOURCE")
    PINTEREST_ENABLED = enabled("PINTEREST_ENABLED", "1")
    PINTEREST_SESS = get("PINTEREST_SESS")
    pin = initialize_pinterest_status(
        env_exists=ENV_FILE_EXISTS or bool(PINTEREST_SESS),
        enabled=PINTEREST_ENABLED,
        cookie_value=PINTEREST_SESS,
        source="env" if PINTEREST_SESS else None,
        attempts=[],
    )
    update_source_status(
        "pinterest",
        enabled=PINTEREST_ENABLED,
        status=pin["status"],
        message=pin["message"],
        skipped=True,
    )
    for name, active, needs_key in (
        ("local", ENABLE_LOCAL_SOURCE, False),
        ("duckduckgo", ENABLE_DUCKDUCKGO_SOURCE, False),
        ("pexels", ENABLE_PEXELS_SOURCE, not PEXELS_API_KEY),
        ("pixabay", ENABLE_PIXABAY_SOURCE, not PIXABAY_API_KEY),
    ):
        status = (
            ("not_configured" if needs_key else "ready") if active else STATUS_DISABLED
        )
        update_source_status(
            name,
            enabled=status == "ready",
            status=status,
            message=status,
            skipped=status != "ready",
        )
    return get_runtime_status()


CATEGORIES = ["texture", "road", "architecture", "function", "atmosphere"]
CATEGORY_LABELS = {
    "texture": "肌理",
    "road": "路网",
    "architecture": "建筑",
    "function": "业态",
    "atmosphere": "氛围",
}

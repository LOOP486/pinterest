import json
from typing import List, Optional

import httpx

from .config import (
    AI_API_KEY,
    AI_MODEL,
    AI_PROVIDER,
    DEEPSEEK_API_KEY,
    DEEPSEEK_MODEL,
    DEEPSEEK_SKIP,
)
from .parser import collect_seed_terms, expand, parse

DEEPSEEK_ENDPOINT = "https://api.deepseek.com/chat/completions"
OPENAI_ENDPOINT = "https://api.openai.com/v1/chat/completions"
ANTHROPIC_ENDPOINT = "https://api.anthropic.com/v1/messages"

SYSTEM_PROMPT = (
    "You are a visual research assistant for urban / architectural designers. "
    "Given a brief design description (Chinese or English), output diverse English "
    "image search queries that maximize visual coverage. Mix viewpoints (master "
    "plan, aerial, street level, facade, interior, atmosphere), specificity "
    "(generic terms vs. real city/era references), and visual mediums "
    "(photo, illustration, concept art, blueprint). "
    "Return ONLY a JSON object: {\"queries\": [\"...\", \"...\"]}. "
    "No markdown, no explanation."
)

VARIANT_SYSTEM_PROMPT = (
    "You are a visual research assistant for urban / architectural designers. "
    "The user already has a set of image search queries about a design brief and "
    "now wants ADDITIONAL queries that explore the SAME brief from DIFFERENT angles "
    "to surface fresh imagery. Stay grounded in the original brief, but deliberately "
    "vary at least one of: viewpoint (aerial/section/axonometric/street/interior/"
    "detail), medium (photo/diagram/blueprint/concept art/sketch/film still), era "
    "(historical / 1970s archive / contemporary / speculative future), weather/time "
    "(night, rain, snow, golden hour), material (concrete, brick, timber, glass), "
    "and scale (city / district / block / parcel / facade / texture). "
    "Avoid producing queries that are paraphrases of the already-used list — they "
    "must be visually distinct enough to retrieve different images. "
    "Return ONLY a JSON object: {\"queries\": [\"...\", \"...\"]}. "
    "No markdown, no explanation."
)

# Augmentation suffixes used by the fallback path when we need extra variant
# queries beyond what the local Chinese→English dictionary produces.
_VARIANT_SUFFIXES = [
    "aerial view",
    "section view",
    "axonometric",
    "street level photograph",
    "facade detail",
    "night scene",
    "rainy atmosphere",
    "winter snow",
    "golden hour",
    "1970s archive photo",
    "blueprint diagram",
    "concept art illustration",
    "historical engraving",
    "satellite map",
    "isometric illustration",
    "interior view",
    "material close-up",
    "site plan drawing",
    "morning fog",
    "long exposure",
]

_DEFAULT_URBAN_CONTEXTS = [
    "city street",
    "urban alley",
    "cityscape",
    "architecture",
    "street market",
    "high density city",
    "urban design",
    "public space",
]

_DEFAULT_VISUAL_MODIFIERS = [
    "night scene",
    "neon lights",
    "rainy atmosphere",
    "street level photography",
    "concept art",
    "aerial view",
    "facade detail",
    "cinematic lighting",
]


def sync_from_config() -> None:
    """Copy reloaded runtime AI config into this module's request path."""
    from . import config

    global AI_API_KEY, AI_MODEL, AI_PROVIDER, DEEPSEEK_API_KEY, DEEPSEEK_MODEL, DEEPSEEK_SKIP
    AI_API_KEY = config.AI_API_KEY
    AI_MODEL = config.AI_MODEL
    AI_PROVIDER = config.AI_PROVIDER
    DEEPSEEK_API_KEY = config.DEEPSEEK_API_KEY
    DEEPSEEK_MODEL = config.DEEPSEEK_MODEL
    DEEPSEEK_SKIP = config.DEEPSEEK_SKIP


async def expand_queries(
    description: str,
    n: int = 10,
    exclude: Optional[List[str]] = None,
    variant: bool = False,
) -> List[str]:
    """Expand a brief into up to `n` English image-search queries.

    `exclude`: list of queries already used in prior rounds — output will not
    contain any case-insensitive duplicates of these.
    `variant`: when True, prompt is tuned to deliberately surface DIFFERENT
    angles than the seed set (used by "find similar" rounds 2+).
    """
    desc = description.strip()
    if not desc:
        return []
    excl_lower = {q.strip().lower() for q in (exclude or []) if q and q.strip()}

    if DEEPSEEK_SKIP:
        return [] if desc.lower() in excl_lower else [desc]

    provider = AI_PROVIDER or "deepseek"
    api_key = DEEPSEEK_API_KEY if provider == "deepseek" else AI_API_KEY
    model = DEEPSEEK_MODEL if provider == "deepseek" else AI_MODEL
    if api_key:
        try:
            qs = await _chat_completion_expand(
                provider, api_key, model, desc, n, exclude or [], variant
            )
            qs = [q for q in qs if q.lower() not in excl_lower]
            if qs:
                return _dedup(qs, n)
        except Exception:
            pass
    fb = _fallback_expand(desc, n, variant=variant)
    fb = [q for q in fb if q.lower() not in excl_lower]
    return _dedup(fb, n)


async def _deepseek_expand(
    description: str,
    n: int,
    exclude: List[str],
    variant: bool,
) -> List[str]:
    return await _chat_completion_expand(
        "deepseek", DEEPSEEK_API_KEY, DEEPSEEK_MODEL, description, n, exclude, variant
    )


async def _chat_completion_expand(
    provider: str,
    api_key: str,
    model: str,
    description: str,
    n: int,
    exclude: List[str],
    variant: bool,
) -> List[str]:
    if provider == "claude":
        return await _anthropic_expand(api_key, model, description, n, exclude, variant)
    return await _openai_compatible_expand(
        provider, api_key, model, description, n, exclude, variant
    )


async def _openai_compatible_expand(
    provider: str,
    api_key: str,
    model: str,
    description: str,
    n: int,
    exclude: List[str],
    variant: bool,
) -> List[str]:
    sys_prompt = VARIANT_SYSTEM_PROMPT if variant else SYSTEM_PROMPT
    user_msg = f"Brief: {description}\nReturn exactly {n} queries."
    if exclude:
        # Trim very long exclude lists to keep token cost bounded.
        trimmed = exclude[-60:]
        user_msg += (
            "\n\nAlready-used queries (avoid producing these or close paraphrases, "
            "case-insensitive):\n- "
            + "\n- ".join(trimmed)
        )
    payload = {
        "model": model,
        "messages": [
            {"role": "system", "content": sys_prompt},
            {"role": "user", "content": user_msg},
        ],
        "response_format": {"type": "json_object"},
        "temperature": 0.85 if variant else 0.7,
        "max_tokens": 800,
    }
    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
    }
    endpoint = DEEPSEEK_ENDPOINT if provider == "deepseek" else OPENAI_ENDPOINT
    async with httpx.AsyncClient(timeout=40) as client:
        resp = await client.post(endpoint, headers=headers, json=payload)
    if resp.status_code != 200:
        return []
    content = resp.json()["choices"][0]["message"]["content"]
    data = json.loads(content)
    raw = data.get("queries") or data.get("results") or []
    return [str(q).strip() for q in raw if str(q).strip()]


async def _anthropic_expand(
    api_key: str,
    model: str,
    description: str,
    n: int,
    exclude: List[str],
    variant: bool,
) -> List[str]:
    sys_prompt = VARIANT_SYSTEM_PROMPT if variant else SYSTEM_PROMPT
    user_msg = f"Brief: {description}\nReturn exactly {n} queries."
    if exclude:
        trimmed = exclude[-60:]
        user_msg += (
            "\n\nAlready-used queries (avoid producing these or close paraphrases, "
            "case-insensitive):\n- "
            + "\n- ".join(trimmed)
        )
    payload = {
        "model": model,
        "system": sys_prompt,
        "messages": [{"role": "user", "content": user_msg}],
        "temperature": 0.85 if variant else 0.7,
        "max_tokens": 800,
    }
    headers = {
        "x-api-key": api_key,
        "anthropic-version": "2023-06-01",
        "Content-Type": "application/json",
    }
    async with httpx.AsyncClient(timeout=40) as client:
        resp = await client.post(ANTHROPIC_ENDPOINT, headers=headers, json=payload)
    if resp.status_code != 200:
        return []
    blocks = resp.json().get("content") or []
    text = "".join(str(block.get("text") or "") for block in blocks if isinstance(block, dict))
    data = json.loads(text)
    raw = data.get("queries") or data.get("results") or []
    return [str(q).strip() for q in raw if str(q).strip()]


def _fallback_expand(description: str, n: int, variant: bool = False) -> List[str]:
    parsed = parse(description)
    expanded = expand(parsed)
    seeds = collect_seed_terms(description, expanded)

    style_terms = expanded.get("style") or []
    space_terms = expanded.get("space") or []
    function_terms = expanded.get("function") or []
    atmosphere_terms = expanded.get("atmosphere") or []

    base_seeds = style_terms or seeds[:2]
    if not base_seeds:
        base_seeds = [description]

    out: List[str] = []
    for seed in base_seeds:
        for ctx in _DEFAULT_URBAN_CONTEXTS:
            out.append(f"{seed} {ctx}")
        for mod in _DEFAULT_VISUAL_MODIFIERS:
            out.append(f"{seed} {mod}")

    for seed in base_seeds:
        for space in space_terms[:4]:
            out.append(f"{seed} {space}")
        for func in function_terms[:4]:
            out.append(f"{seed} {func}")
        for mood in atmosphere_terms[:4]:
            out.append(f"{seed} {mood}")

    for seed in seeds[:4]:
        out.append(seed)

    # Keep original input as the last fallback, but avoid raw-only behavior.
    out.append(description)

    if variant:
        variant_out = list(out)
        seeds_for_variant = out[: max(3, len(out) // 3)]
        for s in seeds_for_variant:
            for suf in _VARIANT_SUFFIXES:
                variant_out.append(f"{s} {suf}")
        return variant_out

    return _dedup(out, n)


def _dedup(items: List[str], n: int) -> List[str]:
    seen = set()
    out = []
    for q in items:
        k = q.lower()
        if k in seen:
            continue
        seen.add(k)
        out.append(q)
    return out[:n]

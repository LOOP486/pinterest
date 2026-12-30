import logging
from tempfile import NamedTemporaryFile
import asyncio
import json
import re
import shutil
import time
from collections import Counter
from pathlib import Path
from typing import Any, AsyncIterator, Dict, List, Optional, Tuple

import httpx

from .adapters.base import ImageResult, SearchAdapter
from .adapters.duckduckgo import DuckDuckGoAdapter
from .adapters.local import LocalAdapter, checked_image
from .adapters.pexels import PexelsAdapter
from .adapters.pinterest import PinterestAdapter
from .adapters.pixabay import PixabayAdapter
from . import config
from .db import connect
from .llm import expand_queries
from .runtime_status import (
    STATUS_AUTH_FAILED,
    STATUS_ENDPOINT_CHANGED,
    STATUS_UNAUTHENTICATED,
    STATUS_AUTH_OK,
    STATUS_COOKIE_EXPIRED,
    STATUS_COOKIE_MISSING,
    STATUS_DISABLED,
    STATUS_NETWORK_ERROR,
    STATUS_NOT_CONFIGURED,
    STATUS_PARSER_ERROR,
    STATUS_RATE_LIMITED,
    mark_source_ready,
    mark_source_skipped,
    update_pinterest_status,
    update_source_status,
)

PER_QUERY_LIMIT = 5
DOWNLOAD_CONCURRENCY = 12
SEARCH_CONCURRENCY = 8

SUCCESS_STATUSES = {STATUS_AUTH_OK, "ok", "ready"}


def _default_source_row(source: str) -> Dict[str, Any]:
    return {
        "name": source,
        "enabled": False,
        "status": "skipped",
        "message": "",
        "queries": 0,
        "returned": 0,
        "last_error_code": "",
        "last_error": "",
        "last_http_status": None,
        "last_duration_ms": None,
        "skipped": True,
    }


async def _resolve_search_adapters(
    *, force_pinterest_probe: bool = False
) -> Tuple[List[SearchAdapter], Dict[str, Dict[str, Any]]]:
    adapters: List[SearchAdapter] = []
    source_rows: Dict[str, Dict[str, Any]] = {}

    if config.ENABLE_LOCAL_SOURCE:
        adapters.append(LocalAdapter())
        source_rows["local"] = mark_source_ready(
            "local", message="本地图库已启用（data/library）。"
        )
    else:
        source_rows["local"] = mark_source_skipped(
            "local",
            message="本地图库已禁用（ENABLE_LOCAL_SOURCE=0）。",
            error_code="disabled",
        )

    pinterest = PinterestAdapter()
    pin = await pinterest.probe_auth(force=force_pinterest_probe)
    pin_status = str(pin.get("status") or STATUS_NOT_CONFIGURED)
    pin_message = str(pin.get("message") or "")
    pin_error_code = str(pin.get("last_error_code") or "")
    if pin_status == STATUS_AUTH_OK:
        adapters.append(pinterest)
        source_rows["pinterest"] = mark_source_ready(
            "pinterest", message=pin_message or "Pinterest 登录态有效。"
        )
    else:
        source_rows["pinterest"] = mark_source_skipped(
            "pinterest",
            message=pin_message or "Pinterest 不可用，已自动跳过。",
            error_code=pin_error_code or pin_status or "unavailable",
            status=pin_status,
        )

    if config.ENABLE_DUCKDUCKGO_SOURCE:
        adapters.append(DuckDuckGoAdapter())
        source_rows["duckduckgo"] = mark_source_ready(
            "duckduckgo", message="DuckDuckGo 图源已启用。"
        )
    else:
        source_rows["duckduckgo"] = mark_source_skipped(
            "duckduckgo",
            message="DuckDuckGo 图源默认关闭（ENABLE_DUCKDUCKGO_SOURCE=0）。",
            error_code="disabled",
            status=STATUS_DISABLED,
        )

    if config.ENABLE_PEXELS_SOURCE and config.PEXELS_API_KEY:
        adapters.append(PexelsAdapter())
        source_rows["pexels"] = mark_source_ready(
            "pexels", message="Pexels 图源已启用。"
        )
    elif config.ENABLE_PEXELS_SOURCE and not config.PEXELS_API_KEY:
        source_rows["pexels"] = mark_source_skipped(
            "pexels",
            message="Pexels 已启用但缺少 PEXELS_API_KEY。",
            error_code="missing_api_key",
            status=STATUS_NOT_CONFIGURED,
        )
    else:
        source_rows["pexels"] = mark_source_skipped(
            "pexels",
            message="Pexels 图源默认关闭（ENABLE_PEXELS_SOURCE=0）。",
            error_code="disabled",
            status=STATUS_DISABLED,
        )

    if config.ENABLE_PIXABAY_SOURCE and config.PIXABAY_API_KEY:
        adapters.append(PixabayAdapter())
        source_rows["pixabay"] = mark_source_ready(
            "pixabay", message="Pixabay 图源已启用。"
        )
    elif config.ENABLE_PIXABAY_SOURCE and not config.PIXABAY_API_KEY:
        source_rows["pixabay"] = mark_source_skipped(
            "pixabay",
            message="Pixabay 已启用但缺少 PIXABAY_API_KEY。",
            error_code="missing_api_key",
            status=STATUS_NOT_CONFIGURED,
        )
    else:
        source_rows["pixabay"] = mark_source_skipped(
            "pixabay",
            message="Pixabay 图源默认关闭（ENABLE_PIXABAY_SOURCE=0）。",
            error_code="disabled",
            status=STATUS_DISABLED,
        )

    return adapters, source_rows


def _merge_source_rows(
    bootstrap: Dict[str, Dict[str, Any]],
    fanout: Dict[str, Dict[str, Any]],
) -> Dict[str, Dict[str, Any]]:
    out: Dict[str, Dict[str, Any]] = {}
    keys = set(bootstrap) | set(fanout)
    for source in keys:
        row = _default_source_row(source)
        row.update(dict(bootstrap.get(source) or {}))
        stats = dict(fanout.get(source) or {})
        if stats:
            row["queries"] = int(stats.get("queries") or 0)
            row["returned"] = int(stats.get("returned") or 0)
            row["last_http_status"] = stats.get("last_http_status")
            row["last_duration_ms"] = stats.get("last_duration_ms")
            err_code = str(stats.get("last_error_code") or "")
            err_text = str(stats.get("last_error") or "")
            status = str(stats.get("status") or row.get("status") or "ready")
            row["last_error_code"] = err_code
            row["last_error"] = err_text
            row["status"] = status
            row["skipped"] = (
                bool(stats.get("skipped"))
                if "skipped" in stats
                else bool(row.get("skipped"))
            )
            if row["queries"] > 0:
                row["enabled"] = True
            if row["queries"] > 0 and status in SUCCESS_STATUSES:
                row["message"] = f"{source} 返回 {row['returned']} 张。"
            elif row["queries"] > 0:
                row["message"] = (
                    err_text or row.get("message") or f"{source} 查询失败。"
                )
        out[source] = row
    return out


def _sync_runtime_source_rows(source_rows: Dict[str, Dict[str, Any]]) -> None:
    for source, row in source_rows.items():
        update_source_status(
            source,
            enabled=bool(row.get("enabled")),
            status=str(row.get("status") or "ready"),
            message=str(row.get("message") or ""),
            error_code=str(row.get("last_error_code") or ""),
            error_text=str(row.get("last_error") or ""),
            result_count=int(row.get("returned") or row.get("last_result_count") or 0),
            duration_ms=int(row.get("last_duration_ms") or 0)
            if row.get("last_duration_ms") is not None
            else None,
            skipped=bool(row.get("skipped")),
        )

    pin = source_rows.get("pinterest") or {}
    if not pin:
        return
    status = str(pin.get("status") or STATUS_NOT_CONFIGURED)
    if status == STATUS_AUTH_OK:
        update_pinterest_status(
            status=STATUS_AUTH_OK,
            authenticated=True,
            message=str(pin.get("message") or "Pinterest 登录态有效。"),
            error_code="",
            error_text="",
            result_count=int(pin.get("returned") or 0),
        )
    elif status in {
        STATUS_COOKIE_MISSING,
        STATUS_NOT_CONFIGURED,
        STATUS_AUTH_FAILED,
        STATUS_ENDPOINT_CHANGED,
        STATUS_UNAUTHENTICATED,
        STATUS_COOKIE_EXPIRED,
        STATUS_NETWORK_ERROR,
        STATUS_PARSER_ERROR,
        STATUS_RATE_LIMITED,
        STATUS_DISABLED,
    }:
        update_pinterest_status(
            status=status,
            authenticated=False,
            message=str(pin.get("message") or "Pinterest 不可用。"),
            error_code=str(pin.get("last_error_code") or status),
            error_text=str(pin.get("last_error") or ""),
            http_status=pin.get("last_http_status"),
            result_count=int(pin.get("returned") or 0),
            duration_ms=pin.get("last_duration_ms"),
        )


async def run_pinterest_test(force: bool = True) -> Dict[str, Any]:
    adapter = PinterestAdapter()
    pin = await adapter.probe_auth(force=force, max_age_sec=0 if force else 180)
    status = str(pin.get("status") or STATUS_NOT_CONFIGURED)
    if status == STATUS_AUTH_OK:
        mark_source_ready(
            "pinterest", message=str(pin.get("message") or "Pinterest 登录态有效。")
        )
    else:
        mark_source_skipped(
            "pinterest",
            message=str(pin.get("message") or "Pinterest 不可用。"),
            error_code=str(pin.get("last_error_code") or status),
            status=status,
        )
    return pin


async def run_search(
    description: str,
    per_query_limit: int = PER_QUERY_LIMIT,
    append_to: Optional[int] = None,
) -> dict:
    """Run an image search.

    When ``append_to`` is None this creates a brand-new ``searches`` row
    and stores results at round 0. When ``append_to`` is the id of an
    existing search, this appends to that search at ``round = max+1``,
    merging the new prompt's expanded queries into ``parsed_json``.

    Returns ``{search_id, added, round, query_count, queries}``.
    """
    queries = await expand_queries(description, n=10)
    adapters, source_bootstrap = await _resolve_search_adapters(
        force_pinterest_probe=False
    )

    target_round = 0
    if append_to is not None:
        with connect() as con:
            existing = con.execute(
                "SELECT id, parsed_json FROM searches WHERE id=?",
                (append_to,),
            ).fetchone()
            if not existing:
                raise ValueError(f"search {append_to} not found")
            try:
                parsed = json.loads(existing["parsed_json"] or "{}")
            except Exception:
                parsed = {}
            existing_qs = parsed.get("queries") or []
            used = parsed.get("used_queries") or list(existing_qs)
            history = parsed.get("prompt_history") or []
            history.append(description)
            parsed["queries"] = list(dict.fromkeys(existing_qs + queries))
            parsed["used_queries"] = list(dict.fromkeys(used + queries))
            parsed["prompt_history"] = history
            con.execute(
                "UPDATE searches SET parsed_json=? WHERE id=?",
                (json.dumps(parsed, ensure_ascii=False), append_to),
            )
            max_round = con.execute(
                "SELECT COALESCE(MAX(round), 0) FROM images WHERE search_id=?",
                (append_to,),
            ).fetchone()[0]
        search_id = append_to
        # An append rides along the most recent existing round — it is NOT
        # a new "find similar" round. The frontend groups by
        # (round, category), so multiple appends made before the next
        # find-similar all merge under "第 N 轮的追加".
        target_round = max_round
    else:
        with connect() as con:
            cur = con.execute(
                "INSERT INTO searches(description, parsed_json) VALUES (?, ?)",
                (
                    description,
                    json.dumps(
                        {"queries": queries, "used_queries": list(queries)},
                        ensure_ascii=False,
                    ),
                ),
            )
            search_id = cur.lastrowid

    flat, source_stats = await search_queries(adapters, queries, per_query_limit)
    source_rows = _merge_source_rows(source_bootstrap, source_stats)
    _sync_runtime_source_rows(source_rows)

    category = "all" if target_round == 0 else "append"
    ids, missing = await save_images(search_id, flat, category, target_round)
    return {
        "search_id": search_id,
        "added": len(ids),
        "missing": missing,
        "round": target_round,
        "query_count": len(queries),
        "queries": queries,
        "source_status": source_rows,
    }


async def save_images(
    search_id: int,
    items: list,
    category: str,
    round_id: int = 0,
    reason: str = "",
    *,
    require_local: bool = False,
):
    unique = {}
    for query, item in items:
        unique.setdefault((item.source, item.source_id), (query, item))
    flat = _dedup_against_db(search_id, list(unique.values()))
    paths = await _materialize_all([it for _, it in flat])
    ids, missing = [], 0
    with connect() as con:
        for (query, item), path in zip(flat, paths):
            if not path:
                missing += 1
                if require_local:
                    continue
            cur = con.execute(
                """INSERT OR IGNORE INTO images
                   (search_id, category, source, source_id, query, title, page_url,
                    thumb_url, image_url, local_path, width, height, round, reason)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    search_id,
                    category,
                    item.source,
                    item.source_id,
                    query,
                    item.title,
                    item.page_url,
                    item.thumb_url,
                    item.image_url if item.source != "local" else "",
                    str(path) if path else None,
                    item.width,
                    item.height,
                    round_id,
                    reason,
                ),
            )
            if cur.rowcount:
                ids.append(cur.lastrowid)
    return ids, missing


async def run_similar(search_id: int, per_pin_limit: int = 12) -> dict:
    """Find more images similar in spirit to the user's favorited set."""
    with connect() as con:
        s_row = con.execute(
            "SELECT description, parsed_json FROM searches WHERE id=?",
            (search_id,),
        ).fetchone()
        rows = con.execute(
            """SELECT id, source, source_id, query, title FROM images
               WHERE search_id=? AND favorited=1 AND discarded=0""",
            (search_id,),
        ).fetchall()
        max_round = con.execute(
            "SELECT COALESCE(MAX(round), 0) FROM images WHERE search_id=?",
            (search_id,),
        ).fetchone()[0]

    if not s_row:
        return {"added": 0, "round": max_round, "reason": "no_search"}
    if not rows:
        return {"added": 0, "round": max_round, "reason": "no_favorites"}

    description = s_row["description"] or ""
    try:
        parsed = json.loads(s_row["parsed_json"] or "{}")
    except Exception:
        parsed = {}
    original_queries: List[str] = parsed.get("queries", []) or []
    used_queries: List[str] = parsed.get("used_queries") or list(original_queries)
    seeded_ids: set = set(parsed.get("seeded_image_ids") or [])

    # Only seed from favorites the user has picked SINCE the last call.
    fresh_rows = [r for r in rows if r["id"] not in seeded_ids]
    if not fresh_rows:
        return {
            "added": 0,
            "round": max_round,
            "reason": "no_new_favorites",
        }

    def _clean(s: str) -> str:
        if not s:
            return ""
        low = s.lower()
        if low.startswith("similar:") or low == "similar":
            return ""
        return s.strip()

    adapters, source_bootstrap = await _resolve_search_adapters(
        force_pinterest_probe=False
    )
    _sync_runtime_source_rows(source_bootstrap)

    # --- 1. Best-effort Pinterest related (only on FRESH favorites) -------
    pin_rows = [r for r in fresh_rows if r["source"] == "pinterest" and r["source_id"]]
    pinterest = next((a for a in adapters if isinstance(a, PinterestAdapter)), None)
    related_flat: List[Tuple[str, ImageResult]] = []
    if pinterest is not None and pin_rows:
        pin_fallback = {
            r["source_id"]: (_clean(r["query"] or "") or _clean(r["title"] or ""))
            for r in pin_rows
        }
        sem = asyncio.Semaphore(5)

        async def _one(pid: str):
            async with sem:
                try:
                    items = await pinterest.related(
                        pid,
                        limit=per_pin_limit,
                        # Don't ask the adapter to fall back on its own —
                        # we'll do the variant-query fanout ourselves
                        # below, and a per-pin fallback would just refetch
                        # round-0 queries and produce duplicates.
                        fallback_query="",
                    )
                except Exception as exc:
                    logging.warning("image operation failed: %s", type(exc).__name__)
                    items = []
                return pid, items

        related_results = await asyncio.gather(*[_one(p) for p in pin_fallback])
        seen_keys = set()
        for pid, items in related_results:
            src_query = pin_fallback.get(pid, "") or ""
            for it in items:
                key = (it.source, it.source_id)
                if key in seen_keys:
                    continue
                seen_keys.add(key)
                related_flat.append((src_query, it))

    # --- 2. Variant-query fanout (seed only from FRESH favorites) ---------
    bag: Counter = Counter()
    for r in fresh_rows:
        for txt in (_clean(r["query"] or ""), _clean(r["title"] or "")):
            if txt:
                bag[txt] += 1
    seed_text = ", ".join([t for t, _ in bag.most_common(5)]) or description

    variant_queries = await expand_queries(
        seed_text,
        n=12,
        exclude=used_queries,
        variant=True,
    )

    # --- 3. Persist incrementally as search results arrive ----------------
    next_round = max_round + 1
    added = 0
    pending_downloads: List[ImageResult] = []

    with connect() as con:
        existing = con.execute(
            "SELECT source, source_id FROM images WHERE search_id=?",
            (search_id,),
        ).fetchall()
        seen_in_db = {(r["source"], r["source_id"]) for r in existing}

        def _insert_one(q: str, it: ImageResult) -> None:
            nonlocal added
            key = (it.source, it.source_id)
            if key in seen_in_db:
                return
            cur = con.execute(
                """INSERT OR IGNORE INTO images
                   (search_id, category, source, source_id, query, title,
                    page_url, thumb_url, image_url, local_path,
                    width, height, round)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    search_id,
                    "similar",
                    it.source,
                    it.source_id,
                    q,
                    it.title,
                    it.page_url,
                    it.thumb_url,
                    it.image_url,
                    None,
                    it.width,
                    it.height,
                    next_round,
                ),
            )
            if cur.rowcount:
                seen_in_db.add(key)
                added += 1
                pending_downloads.append(it)
                # Make the new row visible to polling clients immediately.
                con.commit()

        # 3.1 Related pins (if any) first.
        for q, it in related_flat:
            _insert_one(q, it)

        # 3.2 Variant search fanout in completion order (incremental).
        if variant_queries:
            async for q, it in _fanout_search_stream(
                adapters, variant_queries, PER_QUERY_LIMIT
            ):
                _insert_one(q, it)

        # Persist used_queries (so next round excludes them) and consumed
        # favorite ids (so they aren't re-seeded next round).
        new_used = list(dict.fromkeys(used_queries + variant_queries))
        new_seeded = sorted(seeded_ids | {r["id"] for r in fresh_rows})
        new_parsed = dict(parsed)
        new_parsed["queries"] = original_queries or new_used
        new_parsed["used_queries"] = new_used
        new_parsed["seeded_image_ids"] = new_seeded
        con.execute(
            "UPDATE searches SET parsed_json=? WHERE id=?",
            (json.dumps(new_parsed, ensure_ascii=False), search_id),
        )

    # Warm local cache in background; UI already renders remote URLs.
    if pending_downloads:
        asyncio.create_task(_backfill_local_paths(search_id, pending_downloads))

    if added == 0:
        return {"added": 0, "round": max_round, "reason": "exhausted"}
    return {"added": added, "round": next_round}


async def search_queries(
    adapters: List[SearchAdapter], queries: List[str], per_query_limit: int
) -> Tuple[List[Tuple[str, ImageResult]], Dict[str, Dict[str, Any]]]:
    sem = asyncio.Semaphore(SEARCH_CONCURRENCY)

    async def _one(adapter: SearchAdapter, q: str):
        started = time.perf_counter()
        diag: Dict[str, Any] = {
            "status": "ok",
            "error_code": "",
            "message": "",
            "http_status": None,
            "result_count": 0,
            "duration_ms": None,
            "skipped": False,
        }
        try:
            if isinstance(adapter, PinterestAdapter):
                items, diag = await adapter.search_with_diagnostics(
                    q, limit=per_query_limit
                )
            else:
                items = await adapter.search(q, limit=per_query_limit)
                diag["result_count"] = len(items)
        except Exception as exc:
            items = []
            diag.update(
                {
                    "status": STATUS_NETWORK_ERROR,
                    "error_code": type(exc).__name__,
                    "message": f"{adapter.name} 查询失败：{type(exc).__name__}",
                }
            )
        if diag.get("duration_ms") is None:
            diag["duration_ms"] = int((time.perf_counter() - started) * 1000)
        return q, adapter.name, items, diag

    async def _guarded(adapter: SearchAdapter, q: str):
        async with sem:
            return await _one(adapter, q)

    tasks = [_guarded(a, q) for a in adapters for q in queries]
    results = await asyncio.gather(*tasks)

    seen = set()
    flat: List[Tuple[str, ImageResult]] = []
    source_stats: Dict[str, Dict[str, Any]] = {}

    def _row(name: str) -> Dict[str, Any]:
        row = source_stats.get(name)
        if row is None:
            row = {
                "queries": 0,
                "returned": 0,
                "status": "ok",
                "last_error_code": "",
                "last_error": "",
                "last_http_status": None,
                "last_duration_ms": None,
                "skipped": False,
            }
            source_stats[name] = row
        return row

    for q, source, items, diag in results:
        row = _row(source)
        row["queries"] += 1
        row["returned"] += len(items)
        row["last_http_status"] = diag.get("http_status")
        row["last_duration_ms"] = diag.get("duration_ms")
        status = str(diag.get("status") or "ok")
        row["status"] = status if status != "ok" else row.get("status", "ok")
        if diag.get("skipped"):
            row["skipped"] = True
        error_code = str(diag.get("error_code") or "")
        message = str(diag.get("message") or "")
        if status not in SUCCESS_STATUSES or error_code:
            row["last_error_code"] = error_code or status
            row["last_error"] = message

        for it in items:
            key = (it.source, it.source_id)
            if key in seen:
                continue
            seen.add(key)
            flat.append((q, it))
    return flat, source_stats


async def _fanout_search_stream(
    adapters: List[SearchAdapter], queries: List[str], per_query_limit: int
) -> AsyncIterator[Tuple[str, ImageResult]]:
    """Yield deduped results as each query task finishes."""
    sem = asyncio.Semaphore(SEARCH_CONCURRENCY)

    async def _one(adapter: SearchAdapter, q: str):
        async with sem:
            try:
                if isinstance(adapter, PinterestAdapter):
                    items, _diag = await adapter.search_with_diagnostics(
                        q, limit=per_query_limit
                    )
                else:
                    items = await adapter.search(q, limit=per_query_limit)
            except Exception:
                items = []
            return q, items

    tasks = [asyncio.create_task(_one(a, q)) for a in adapters for q in queries]
    seen = set()
    for fut in asyncio.as_completed(tasks):
        q, items = await fut
        for it in items:
            key = (it.source, it.source_id)
            if key in seen:
                continue
            seen.add(key)
            yield q, it


def _dedup_against_db(
    search_id: int, items: List[Tuple[str, ImageResult]]
) -> List[Tuple[str, ImageResult]]:
    with connect() as con:
        rows = con.execute(
            "SELECT source, source_id FROM images WHERE search_id=?",
            (search_id,),
        ).fetchall()
    have = {(r["source"], r["source_id"]) for r in rows}
    return [(q, it) for (q, it) in items if (it.source, it.source_id) not in have]


async def _materialize_all(items: List[ImageResult]) -> List[Optional[Path]]:
    sem = asyncio.Semaphore(DOWNLOAD_CONCURRENCY)
    async with httpx.AsyncClient(timeout=30, follow_redirects=True) as client:
        return await asyncio.gather(*[_materialize(client, sem, it) for it in items])


async def _backfill_local_paths(search_id: int, items: List[ImageResult]) -> None:
    """Best-effort local caching after rows are already visible in UI."""
    try:
        paths = await _materialize_all(items)
        with connect() as con:
            for it, p in zip(items, paths):
                if not p:
                    continue
                con.execute(
                    """UPDATE images
                       SET local_path=?
                       WHERE search_id=? AND source=? AND source_id=?
                         AND (local_path IS NULL OR local_path='')""",
                    (
                        str(p),
                        search_id,
                        it.source,
                        it.source_id,
                    ),
                )
    except Exception as exc:
        logging.warning("image operation failed: %s", type(exc).__name__)


async def _materialize(
    client: httpx.AsyncClient, sem: asyncio.Semaphore, it: ImageResult
) -> Optional[Path]:
    safe_id = re.sub(r"[^A-Za-z0-9_.-]", "_", f"{it.source}_{it.source_id}")

    if it.source == "local":
        src = Path(it.image_url)
        if (
            not src.resolve().is_relative_to(config.LIBRARY_DIR.resolve())
            or not src.is_file()
        ):
            return None
        out = config.IMAGE_DIR / f"{safe_id}{src.suffix.lower() or '.jpg'}"
        try:
            if not out.exists():
                shutil.copyfile(src, out)
            return checked_image(out, config.IMAGE_DIR)
        except (OSError, ValueError):
            return None

    url = it.image_url
    if it.source == "pinterest" and not re.fullmatch(
        r"https://(?:[\w-]+\.)*pinimg\.com/[^\s]+", url or ""
    ):
        return None
    if not url or not url.startswith("http"):
        return None
    ext = ".jpg"
    m = re.search(r"\.(jpg|jpeg|png|webp)(\?|$)", url, re.IGNORECASE)
    if m:
        ext = "." + m.group(1).lower()
    out = config.IMAGE_DIR / f"{safe_id}{ext}"
    if out.exists():
        try:
            return checked_image(out, config.IMAGE_DIR)
        except (OSError, ValueError):
            return None

    async with sem:
        try:
            async with client.stream(
                "GET", url, follow_redirects=it.source != "pinterest"
            ) as resp:
                if resp.status_code != 200:
                    return None
                data = bytearray()
                async for block in resp.aiter_bytes():
                    data.extend(block)
                    if len(data) > 32 * 1024 * 1024:
                        return None
            with NamedTemporaryFile(
                dir=config.IMAGE_DIR, suffix=ext, delete=False
            ) as handle:
                temp = Path(handle.name)
                handle.write(data)
            try:
                checked_image(temp, config.IMAGE_DIR)
                temp.replace(out)
            finally:
                temp.unlink(missing_ok=True)
            return out
        except (OSError, ValueError, httpx.HTTPError):
            return None

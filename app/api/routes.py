import json
import subprocess
import sys
from pathlib import Path
from typing import Optional

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from .. import boards, config
from ..config import (
    BASE_DIR,
    configure_ai_provider,
    get_ai_status,
    get_runtime_status,
    reload_runtime_config_from_env,
)
from ..db import connect
from ..exporter import export_search
from ..services import run_pinterest_test, run_search, run_similar

router = APIRouter()


class SearchRequest(BaseModel):
    description: str
    per_query_limit: int = Field(default=5, ge=1, le=30)
    append_to: Optional[int] = None


class ImageUpdate(BaseModel):
    favorited: Optional[bool] = None
    discarded: Optional[bool] = None


class AiConfigureRequest(BaseModel):
    provider: str
    api_key: str


def _to_served_url(local_path: Optional[str], fallback: Optional[str]) -> Optional[str]:
    if local_path:
        try:
            p = Path(local_path)
            if p.exists() and p.is_file():
                rel = p.relative_to(config.IMAGE_DIR)
                return f"/images/{rel.as_posix()}"
        except Exception:
            pass
    return fallback or None


@router.post("/search")
async def post_search(req: SearchRequest):
    if not req.description.strip():
        raise HTTPException(400, "description is required")
    try:
        return await run_search(
            req.description,
            req.per_query_limit,
            append_to=req.append_to,
        )
    except ValueError as e:
        raise HTTPException(404, str(e))


@router.post("/searches/{sid}/similar")
async def post_similar(sid: int):
    with connect() as con:
        s = con.execute("SELECT id FROM searches WHERE id=?", (sid,)).fetchone()
    if not s:
        raise HTTPException(404, "search not found")
    return await run_similar(sid)


@router.get("/searches")
def list_searches(limit: int = 30):
    with connect() as con:
        rows = con.execute(
            "SELECT id, description, created_at FROM searches ORDER BY id DESC LIMIT ?",
            (limit,),
        ).fetchall()
    return {"items": [dict(r) for r in rows]}


@router.get("/searches/{sid}")
def get_search(sid: int):
    with connect() as con:
        s = con.execute("SELECT * FROM searches WHERE id=?", (sid,)).fetchone()
        if not s:
            raise HTTPException(404, "search not found")
        imgs = con.execute(
            """SELECT * FROM images
               WHERE search_id=? AND discarded=0
               ORDER BY round, id""",
            (sid,),
        ).fetchall()

    items = []
    fav_pin_count = 0
    for img in imgs:
        served = _to_served_url(img["local_path"], img["thumb_url"] or img["image_url"])
        full = _to_served_url(img["local_path"], img["image_url"])
        if img["favorited"] and img["source"] == "pinterest":
            fav_pin_count += 1
        items.append(
            {
                "id": img["id"],
                "title": img["title"],
                "source": img["source"],
                "query": img["query"],
                "thumb_url": served,
                "image_url": full,
                "page_url": img["page_url"],
                "favorited": bool(img["favorited"]),
                "round": img["round"] or 0,
                "category": img["category"] or "all",
                "reason": img["reason"],
                "width": img["width"] or 0,
                "height": img["height"] or 0,
            }
        )

    parsed = {}
    if s["parsed_json"]:
        try:
            parsed = json.loads(s["parsed_json"])
        except Exception:
            parsed = {}

    return {
        "id": s["id"],
        "description": s["description"],
        "queries": parsed.get("queries", []),
        "items": items,
        "favorited_pinterest_count": fav_pin_count,
    }


@router.post("/images/{img_id}")
def update_image(img_id: int, req: ImageUpdate):
    try:
        boards.edit_images(None, [boards.Edit(image_id=img_id, **req.model_dump())])
    except ValueError as exc:
        raise HTTPException(400, str(exc))
    return {"ok": True}


@router.post("/searches/{sid}/discard_unfavorited")
def discard_unfavorited(sid: int):
    with connect() as con:
        cur = con.execute(
            "UPDATE images SET discarded=1 WHERE search_id=? AND favorited=0 AND discarded=0",
            (sid,),
        )
        count = cur.rowcount
    return {"discarded": count}


@router.get("/searches/{sid}/export")
def export(sid: int, only_favorites: bool = True):
    try:
        path = export_search(sid, only_favorites=only_favorites)
    except ValueError as e:
        raise HTTPException(404, str(e))
    from starlette.background import BackgroundTask

    return FileResponse(
        path,
        filename=f"search_{sid}.zip",
        media_type="application/zip",
        background=BackgroundTask(path.unlink, missing_ok=True),
    )


@router.get("/status")
def get_status():
    return get_runtime_status()


@router.get("/ai/status")
def get_ai_status_endpoint():
    return get_ai_status()


@router.post("/ai/configure")
def post_ai_configure(req: AiConfigureRequest):
    try:
        status = configure_ai_provider(req.provider, req.api_key)
    except ValueError as exc:
        raise HTTPException(400, str(exc))
    except Exception as exc:
        raise HTTPException(500, f"failed to save AI config: {type(exc).__name__}")
    return {
        "ok": True,
        "ai": status,
        "message": f"AI 已配置：当前使用 {status.get('provider_label', 'AI')}。",
    }


@router.get("/source-status")
def get_source_status():
    status = get_runtime_status()
    return status.get("sources") or {}


@router.get("/pinterest/status")
def get_pinterest_status():
    status = get_runtime_status()
    return status.get("pinterest") or {}


@router.post("/pinterest/test")
async def post_pinterest_test():
    reload_runtime_config_from_env()
    return await run_pinterest_test(force=True)


@router.post("/pinterest/configure")
def post_pinterest_configure():
    script = BASE_DIR / "configure.bat"
    if not script.exists():
        raise HTTPException(404, "configure.bat not found")

    try:
        if sys.platform.startswith("win"):
            subprocess.Popen(
                ["cmd", "/c", str(script)],
                cwd=str(BASE_DIR),
                creationflags=getattr(subprocess, "CREATE_NEW_CONSOLE", 0),
            )
        else:
            subprocess.Popen([str(script)], cwd=str(BASE_DIR))
    except Exception as exc:
        raise HTTPException(500, f"failed to start configure.bat: {type(exc).__name__}")

    return {
        "ok": True,
        "message": "已打开 Pinterest 配置窗口。完成配置后回到网页点击重新检测。",
    }

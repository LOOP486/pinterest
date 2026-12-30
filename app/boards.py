"""Each board is one workbench search. Both interfaces use the same image IDs."""

from pathlib import Path
from typing import Annotated, Literal
from urllib.parse import urlsplit

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from . import config, services
from .config import UserError
from .adapters.local import LocalAdapter, checked_image
from .adapters.pinterest import PinterestAdapter
from .db import connect
from .runtime_status import ENDPOINT_CHANGED_MESSAGE, STATUS_ENDPOINT_CHANGED

Label = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)
]
Keyword = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=160)
]


class Group(BaseModel):
    model_config = ConfigDict(extra="forbid")
    category: Label
    queries: list[Keyword] = Field(min_length=1, max_length=6)
    reason: str = Field(default="", max_length=600)


class Edit(BaseModel):
    model_config = ConfigDict(extra="forbid")
    image_id: int = Field(gt=0)
    category: Label | None = None
    reason: str | None = Field(default=None, max_length=600)
    favorited: bool | None = None
    discarded: bool | None = None


def create_board(title: str) -> int:
    with connect() as con:
        return con.execute(
            "INSERT INTO searches(description,parsed_json) VALUES (?, '{}')", (title,)
        ).lastrowid


def board_title(board_id: int) -> str:
    with connect() as con:
        row = con.execute(
            "SELECT description FROM searches WHERE id=?", (board_id,)
        ).fetchone()
    if not row:
        raise UserError("找不到图版。")
    return row[0]


def public_url(value: str) -> str:
    """Never publish file paths, credentials, fragments or signed query strings."""
    try:
        url = urlsplit(value or "")
        if (
            url.scheme in ("https", "http")
            and url.hostname
            and not url.username
            and "\\" not in value
        ):
            return url._replace(query="", fragment="").geturl()
    except ValueError:
        pass
    return ""


def list_items(board_id: int, ids=None) -> list:
    board_title(board_id)
    with connect() as con:
        rows = con.execute(
            """SELECT id,category,reason,title,query,source,page_url,favorited,
                               width,height,local_path FROM images
                               WHERE search_id=? AND discarded=0 ORDER BY id""",
            (board_id,),
        )
        items = []
        for row in rows:
            if ids is not None and row["id"] not in ids:
                continue
            item = dict(row)
            path = item.pop("local_path")
            item["saved"] = bool(path and Path(path).is_file())
            item["page_url"] = public_url(item["page_url"])
            items.append(item)
    return items


def edit_images(board_id: int | None, edits: list[Edit]):
    with connect() as con:
        for edit in edits:
            row = con.execute(
                "SELECT search_id,discarded FROM images WHERE id=?", (edit.image_id,)
            ).fetchone()
            if not row or (board_id is not None and board_id != row["search_id"]):
                raise UserError("图片不属于此图版。")
            changes = edit.model_dump(exclude={"image_id"}, exclude_none=True)
            if not changes:
                raise UserError("请指定要修改的内容。")
            if changes.get("discarded", row["discarded"]):
                changes["favorited"] = False
            fields = ", ".join(f"{name}=?" for name in changes)
            con.execute(
                f"UPDATE images SET {fields} WHERE id=?",
                (*changes.values(), edit.image_id),
            )


def saved_path(board_id: int, image_id: int) -> Path:
    with connect() as con:
        row = con.execute(
            """SELECT local_path FROM images
                             WHERE id=? AND search_id=? AND discarded=0""",
            (image_id, board_id),
        ).fetchone()
    if not row or not row[0]:
        raise UserError("图片不可用。")
    return checked_image(Path(row[0]), config.IMAGE_DIR)


async def import_images(board_id: int, files: list[str], category: str, reason: str):
    board_title(board_id)
    adapter = LocalAdapter()
    if not config.ENABLE_LOCAL_SOURCE:
        raise UserError("本地图库已禁用。")
    items = []
    for name in files:
        path = Path(name)
        if path.anchor or ".." in path.parts or ":" in name or "\\" in name:
            raise UserError("只能给出 data/library 内以 / 分隔的相对文件名。")
        items.append(("", adapter.read(adapter.root / path)))
    ids, missing = await services.save_images(
        board_id, items, category, reason=reason, require_local=True
    )
    return {
        "ok": not missing,
        "added": len(ids),
        "missing": missing,
        "items": list_items(board_id, ids),
    }


def search_problem(status: str) -> dict:
    if status == STATUS_ENDPOINT_CHANGED:
        return {"status": status, "action": "stop", "message": ENDPOINT_CHANGED_MESSAGE}
    if status == "parser_error":
        return {"status": status, "action": "stop", "message": "Pinterest 响应无法识别，已停止检索。"}
    if status == "rate_limited":
        return {
            "status": status,
            "action": "stop",
            "message": "请求受限，停止检索，请勿自动重试。",
        }
    if status in {"network_error", "disabled"}:
        return {
            "status": status,
            "action": "stop",
            "message": "检查图源开关或网络，未自动重试。",
        }
    return {
        "status": status,
        "action": "user_login_required",
        "message": "请用户运行 1_首次配置.bat，在可见的专用登录窗口完成登录或验证。请勿索取凭据或自动重试。",
    }


async def search_images(
    board_id: int,
    groups: list[Group],
    per_query_limit: int,
    source: Literal["pinterest", "local"],
):
    board_title(board_id)
    adapter = PinterestAdapter() if source == "pinterest" else LocalAdapter()
    if source == "pinterest":
        config.reload_runtime_config_from_env()
        status = (await adapter.probe_auth())["status"]
        if status != "auth_ok":
            return {"ok": False, "added": 0, **search_problem(status)}
    elif not config.ENABLE_LOCAL_SOURCE:
        raise UserError("本地图库已禁用。")

    ids, missing, problem = [], 0, {}
    for group in groups:
        flat, stats = await services.search_queries(
            [adapter], list(dict.fromkeys(group.queries)), per_query_limit
        )
        status = stats[source]["status"]
        if status not in services.SUCCESS_STATUSES:
            problem = search_problem(status)
            break
        new, failed = await services.save_images(
            board_id, flat, group.category, reason=group.reason, require_local=True
        )
        ids.extend(new)
        missing += failed
    return {
        "ok": not missing and not problem,
        "added": len(ids),
        "missing": missing,
        "items": list_items(board_id, ids),
        **problem,
    }

"""ZIP and offline boards share the same selection and completeness checks."""

import csv
import io
import json
import re
import shutil
import tempfile
import zipfile
from datetime import date
from pathlib import Path, PureWindowsPath

from . import config
from .adapters.local import checked_image
from .boards import board_title, public_url
from .db import connect

TEMPLATE = Path(__file__).with_name("board.html")
UNSAFE = re.compile(r'[<>:"/\\|?*\x00-\x1f]')


def _folder_name(name: str) -> str:
    if (
        not name
        or len(name) > 100
        or name != name.strip()
        or name.endswith(".")
        or UNSAFE.search(name)
        or PureWindowsPath(name).is_reserved()
        or re.fullmatch(r"(CON|PRN|AUX|NUL|COM\d|LPT\d)(\..*)?", name, re.I)
    ):
        raise config.UserError("请使用单个有效目录名，不能使用路径。")
    return name


def _selection(board_id, only_favorites):
    title = board_title(board_id)
    with connect() as con:
        rows = con.execute(
            """SELECT * FROM images WHERE search_id=? AND discarded=0
                              AND (?=0 OR favorited=1) ORDER BY id""",
            (board_id, only_favorites),
        ).fetchall()
    if not rows:
        raise config.UserError("没有符合条件的图片。")
    files, missing = [], []
    for row in rows:
        try:
            path = checked_image(Path(row["local_path"] or ""), config.IMAGE_DIR)
            files.append((row, path))
        except (OSError, ValueError):
            missing.append(str(row["id"]))
    if missing:
        raise config.UserError(
            "导出已取消，以下图片未保存或已损坏，请补齐或移除：" + ", ".join(missing)
        )
    return title, files


def _cell(value):
    text = str(value or "")
    return "'" + text if text.lstrip().startswith(("=", "+", "-", "@")) else text


def export_search(search_id: int, only_favorites: bool = True) -> Path:
    title, files = _selection(search_id, only_favorites)
    manifest = io.StringIO(newline="")
    writer = csv.writer(manifest)
    writer.writerow(
        [
            "category",
            "category_label",
            "filename",
            "source",
            "title",
            "query",
            "page_url",
            "image_url",
            "reason",
        ]
    )
    with tempfile.NamedTemporaryFile(
        dir=config.EXPORT_DIR,
        prefix=f"search_{search_id}_",
        suffix=".zip",
        delete=False,
    ) as output:
        path = Path(output.name)
        with zipfile.ZipFile(output, "w", zipfile.ZIP_DEFLATED) as archive:
            for item, local in files:
                category = item["category"]
                try:
                    folder = _folder_name(category)
                except ValueError:
                    folder = "items"
                name = f"{folder}/{item['id']}{local.suffix}"
                archive.write(local, name)
                writer.writerow(
                    map(
                        _cell,
                        [
                            category,
                            config.CATEGORY_LABELS.get(category, category),
                            name,
                            item["source"],
                            item["title"],
                            item["query"],
                            public_url(item["page_url"]),
                            public_url(item["image_url"]),
                            item["reason"],
                        ],
                    )
                )
            archive.writestr("description.txt", title)
            archive.writestr("manifest.csv", manifest.getvalue().encode("utf-8-sig"))
    return path


def _render(data: dict) -> str:
    payload = json.dumps(data, ensure_ascii=False).replace("<", r"\u003c")
    return TEMPLATE.read_text(encoding="utf-8").replace("<!--BOARD-->", payload)


def refresh(folder: str):
    root = config.output_root()
    directory = root / _folder_name(folder)
    if directory.resolve().parent != root or directory.resolve() != directory:
        raise config.UserError("不能通过链接切换输出目录。")
    source = directory / "board.json"
    if source.resolve().parent != directory:
        raise config.UserError("无效的内容源。")
    data = json.loads(source.read_text(encoding="utf-8"))
    for item in data["items"]:
        if not re.fullmatch(r"images/\d+\.(jpg|jpeg|webp|png)", item["image"]):
            raise config.UserError("图片必须是导出时的相对路径。")
        checked_image(directory / item["image"], directory)
        item["page_url"] = public_url(item.get("page_url"))
    with tempfile.NamedTemporaryFile(
        dir=directory, mode="w", encoding="utf-8", delete=False
    ) as temp:
        temp.write(_render(data))
    Path(temp.name).replace(directory / "index.html")


def export_board(
    board_id: int, only_favorites: bool = False, folder: str | None = None
) -> Path:
    title, files = _selection(board_id, only_favorites)
    topic = UNSAFE.sub("_", title)[:60].strip(" .") or "参考图版"
    name = _folder_name(
        folder if folder is not None else f"{date.today():%Y%m%d}_{topic}"
    )
    root = config.output_root()
    root.mkdir(parents=True, exist_ok=True)
    dest = root / name
    suffix = 2
    while dest.exists() or dest.is_symlink():
        dest = root / f"{name}_{suffix}"
        suffix += 1
    if dest.resolve().parent != root:
        raise config.UserError("导出目录超出允许范围。")
    data = {"title": title, "items": []}
    with tempfile.TemporaryDirectory(dir=root) as stage:
        temp = Path(stage) / "board"
        (temp / "images").mkdir(parents=True)
        for row, path in files:
            relative = f"images/{row['id']}{path.suffix.lower()}"
            shutil.copyfile(path, temp / relative)
            item = {
                k: row[k] or ""
                for k in ("title", "category", "query", "reason", "source")
            }
            item["image"] = relative
            item["page_url"] = public_url(row["page_url"])
            data["items"].append(item)
        (temp / "board.json").write_text(
            json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        (temp / "index.html").write_text(_render(data), encoding="utf-8")
        temp.rename(dest)
    return dest


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(
        description="根据 board.json 更新同目录 index.html"
    )
    parser.add_argument("folder", help="输出根目录下的单个目录名")
    refresh(parser.parse_args().folder)

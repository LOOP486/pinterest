import hashlib
from pathlib import Path
from typing import Optional

from PIL import Image

from .. import config
from .base import ImageResult, SearchAdapter

EXTS = {".jpg", ".jpeg", ".png", ".webp"}


def checked_image(path: Path, root: Path) -> Path:
    resolved = path.resolve()
    if (
        not resolved.is_relative_to(root.resolve())
        or resolved.suffix.lower() not in EXTS
        or not resolved.is_file()
        or resolved.stat().st_size > 32 * 1024 * 1024
    ):
        raise config.UserError("图片缺失、超出图库范围、过大或扩展名不支持。")
    try:
        with Image.open(resolved, formats=["JPEG", "PNG", "WEBP"]) as image:
            if image.width * image.height > 40_000_000:
                raise config.UserError("图片尺寸过大。")
            image.load()
    except (OSError, Image.DecompressionBombError) as exc:
        raise config.UserError("图片无法解码。") from exc
    return resolved


class LocalAdapter(SearchAdapter):
    name = "local"

    def __init__(self, root: Optional[Path] = None):
        self.root = root or config.LIBRARY_DIR

    def read(self, path: Path) -> ImageResult:
        file = checked_image(path, self.root)
        with Image.open(file) as image:
            width, height = image.size
        return ImageResult(
            self.name,
            hashlib.sha256(file.read_bytes()).hexdigest(),
            file.stem,
            "",
            "",
            str(file),
            width,
            height,
        )

    async def search(self, query: str, limit: int = 5) -> list[ImageResult]:
        terms = query.casefold().split()
        results = []
        for file in self.root.rglob("*"):
            if file.suffix.lower() not in EXTS:
                continue
            name = file.relative_to(self.root).as_posix().casefold()
            if terms and not any(t in name for t in terms):
                continue
            try:
                results.append(self.read(file))
            except (ValueError, OSError):
                continue
            if len(results) >= limit:
                break
        return results

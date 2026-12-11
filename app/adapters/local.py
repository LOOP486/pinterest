import hashlib
from pathlib import Path
from typing import List, Optional

from ..config import LIBRARY_DIR
from .base import ImageResult, SearchAdapter

EXTS = {".jpg", ".jpeg", ".png", ".webp"}


class LocalAdapter(SearchAdapter):
    name = "local"

    def __init__(self, root: Optional[Path] = None):
        self.root = root or LIBRARY_DIR

    async def search(self, query: str, limit: int = 5) -> List[ImageResult]:
        if not self.root.exists():
            return []
        terms = [t.lower() for t in query.split() if t]
        results: List[ImageResult] = []
        for f in self.root.rglob("*"):
            if not f.is_file() or f.suffix.lower() not in EXTS:
                continue
            haystack = f.as_posix().lower()
            if terms and not any(t in haystack for t in terms):
                continue
            fid = hashlib.md5(str(f.resolve()).encode()).hexdigest()[:12]
            results.append(
                ImageResult(
                    source=self.name,
                    source_id=fid,
                    title=f.stem,
                    page_url=str(f.resolve()),
                    thumb_url="",
                    image_url=str(f.resolve()),
                )
            )
            if len(results) >= limit:
                break
        return results

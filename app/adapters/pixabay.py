from typing import List

import httpx

from ..config import PIXABAY_API_KEY
from .base import ImageResult, SearchAdapter

ENDPOINT = "https://pixabay.com/api/"


class PixabayAdapter(SearchAdapter):
    name = "pixabay"

    async def search(self, query: str, limit: int = 5) -> List[ImageResult]:
        if not PIXABAY_API_KEY:
            return []
        try:
            async with httpx.AsyncClient(timeout=15) as client:
                resp = await client.get(
                    ENDPOINT,
                    params={
                        "key": PIXABAY_API_KEY,
                        "q": query,
                        "per_page": max(limit, 3),
                        "image_type": "photo",
                        "safesearch": "true",
                    },
                )
            if resp.status_code != 200:
                return []
            data = resp.json()
        except Exception:
            return []

        out: List[ImageResult] = []
        for p in data.get("hits", [])[:limit]:
            out.append(
                ImageResult(
                    source=self.name,
                    source_id=str(p.get("id")),
                    title=p.get("tags") or query,
                    page_url=p.get("pageURL", ""),
                    thumb_url=p.get("previewURL", ""),
                    image_url=p.get("webformatURL") or p.get("largeImageURL", ""),
                    width=p.get("imageWidth", 0) or 0,
                    height=p.get("imageHeight", 0) or 0,
                )
            )
        return out

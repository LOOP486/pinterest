from typing import List

import httpx

from ..config import PEXELS_API_KEY
from .base import ImageResult, SearchAdapter

ENDPOINT = "https://api.pexels.com/v1/search"


class PexelsAdapter(SearchAdapter):
    name = "pexels"

    async def search(self, query: str, limit: int = 5) -> List[ImageResult]:
        if not PEXELS_API_KEY:
            return []
        try:
            async with httpx.AsyncClient(timeout=15) as client:
                resp = await client.get(
                    ENDPOINT,
                    params={"query": query, "per_page": max(limit, 1)},
                    headers={"Authorization": PEXELS_API_KEY},
                )
            if resp.status_code != 200:
                return []
            data = resp.json()
        except Exception:
            return []

        out: List[ImageResult] = []
        for p in data.get("photos", [])[:limit]:
            src = p.get("src") or {}
            out.append(
                ImageResult(
                    source=self.name,
                    source_id=str(p.get("id")),
                    title=p.get("alt") or query,
                    page_url=p.get("url", ""),
                    thumb_url=src.get("medium") or src.get("small") or "",
                    image_url=src.get("large") or src.get("original") or "",
                    width=p.get("width", 0) or 0,
                    height=p.get("height", 0) or 0,
                )
            )
        return out

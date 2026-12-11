import hashlib
import re
from typing import List

import httpx

from .base import ImageResult, SearchAdapter

UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36"


class DuckDuckGoAdapter(SearchAdapter):
    name = "duckduckgo"

    async def search(self, query: str, limit: int = 5) -> List[ImageResult]:
        try:
            async with httpx.AsyncClient(
                timeout=15,
                headers={"User-Agent": UA, "Referer": "https://duckduckgo.com/"},
                follow_redirects=True,
            ) as client:
                r1 = await client.post("https://duckduckgo.com/", data={"q": query})
                m = re.search(r'vqd=["\']?(\d+-\d+(?:-\d+)?)["\']?', r1.text)
                if not m:
                    return []
                vqd = m.group(1)

                r2 = await client.get(
                    "https://duckduckgo.com/i.js",
                    params={
                        "l": "us-en",
                        "o": "json",
                        "q": query,
                        "vqd": vqd,
                        "f": ",,,,,",
                        "p": "1",
                    },
                )
                if r2.status_code != 200:
                    return []
                data = r2.json()
        except Exception:
            return []

        out: List[ImageResult] = []
        for r in (data.get("results") or [])[:limit]:
            img_url = r.get("image") or ""
            if not img_url:
                continue
            sid = hashlib.md5(img_url.encode()).hexdigest()[:16]
            out.append(
                ImageResult(
                    source=self.name,
                    source_id=sid,
                    title=r.get("title") or query,
                    page_url=r.get("url", ""),
                    thumb_url=r.get("thumbnail") or img_url,
                    image_url=img_url,
                    width=int(r.get("width") or 0),
                    height=int(r.get("height") or 0),
                )
            )
        return out

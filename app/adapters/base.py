from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import List


@dataclass
class ImageResult:
    source: str
    source_id: str
    title: str
    page_url: str
    thumb_url: str
    image_url: str
    width: int = 0
    height: int = 0


class SearchAdapter(ABC):
    name: str = "base"

    @abstractmethod
    async def search(self, query: str, limit: int = 5) -> List[ImageResult]:
        ...

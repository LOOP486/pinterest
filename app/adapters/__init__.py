from typing import List

from .base import ImageResult, SearchAdapter
from .duckduckgo import DuckDuckGoAdapter
from .local import LocalAdapter
from .pexels import PexelsAdapter
from .pinterest import PinterestAdapter
from .pixabay import PixabayAdapter


def default_adapters() -> List[SearchAdapter]:
    return [
        LocalAdapter(),
        PinterestAdapter(),
        DuckDuckGoAdapter(),
        PexelsAdapter(),
        PixabayAdapter(),
    ]


__all__ = ["ImageResult", "SearchAdapter", "default_adapters"]

from typing import Dict, List

from .parser import expand

CATEGORY_AUG: Dict[str, List[str]] = {
    "texture": ["urban texture", "city fabric aerial", "satellite view city", "site plan"],
    "road": ["street network", "alley pedestrian street", "road grid"],
    "architecture": ["building facade", "architecture exterior"],
    "function": ["streetscape"],
    "atmosphere": ["mood photography", "ambiance"],
}

CATEGORY_DIMS: Dict[str, List[str]] = {
    "texture": ["space", "style"],
    "road": ["space"],
    "architecture": ["style", "space"],
    "function": ["function", "style"],
    "atmosphere": ["atmosphere", "style"],
}

MAX_QUERIES_PER_CATEGORY = 3


def build_queries(parsed: Dict[str, List[str]], description: str = "") -> Dict[str, List[str]]:
    expanded = expand(parsed)
    queries: Dict[str, List[str]] = {}

    for cat, dims in CATEGORY_DIMS.items():
        seeds: List[str] = []
        for d in dims:
            seeds.extend(expanded.get(d, []))
        seeds = list(dict.fromkeys(seeds))[:3]

        cat_queries: List[str] = []
        augs = CATEGORY_AUG.get(cat) or [""]

        for seed in seeds:
            for aug in augs:
                q = f"{seed} {aug}".strip()
                if q:
                    cat_queries.append(q)

        if not cat_queries and description:
            for aug in augs:
                q = f"{description} {aug}".strip()
                if q:
                    cat_queries.append(q)

        if not cat_queries:
            cat_queries = ["urban " + cat]

        queries[cat] = list(dict.fromkeys(cat_queries))[:MAX_QUERIES_PER_CATEGORY]

    return queries

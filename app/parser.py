import re
from typing import Dict, List

LEXICON: Dict[str, Dict[str, List[str]]] = {
    "style": {
        "现代": ["modern", "contemporary"],
        "复古": ["vintage", "retro"],
        "工业": ["industrial"],
        "极简": ["minimalist"],
        "中式": ["chinese style", "oriental"],
        "日式": ["japanese", "wabi-sabi"],
        "欧式": ["european"],
        "未来": ["futuristic"],
        "赛博朋克": ["cyberpunk"],
        "赛博": ["cyberpunk"],
        "蒸汽朋克": ["steampunk"],
        "废土": ["wasteland", "post apocalyptic"],
        "末日": ["dystopian"],
        "新中式": ["new chinese style"],
        "包豪斯": ["bauhaus"],
        "粗野": ["brutalist"],
    },
    "space": {
        "街区": ["urban block"],
        "广场": ["plaza", "square"],
        "巷道": ["alley", "lane"],
        "院落": ["courtyard"],
        "滨水": ["waterfront", "riverside"],
        "滨海": ["coastal", "seaside"],
        "港口": ["port", "harbor"],
        "海港": ["seaport"],
        "码头": ["wharf", "dock"],
        "公园": ["park"],
        "屋顶": ["rooftop"],
        "立面": ["facade"],
        "街道": ["street"],
        "高密": ["high density urban"],
        "低密": ["low density"],
        "城中村": ["urban village"],
        "贫民窟": ["slum", "favela"],
        "棚户": ["shantytown"],
        "村落": ["village"],
        "山地": ["hillside city", "mountain town"],
        "鸟瞰": ["aerial view", "bird eye view"],
        "平面图": ["plan view", "top down map"],
        "总平面": ["site plan", "master plan"],
        "城市": ["city", "urban"],
        "乡村": ["rural", "countryside"],
    },
    "function": {
        "商业": ["retail", "shopping"],
        "办公": ["office"],
        "居住": ["residential"],
        "文创": ["creative space", "art district"],
        "餐饮": ["restaurant", "cafe"],
        "公共": ["public space"],
        "文化": ["cultural"],
        "市集": ["market", "bazaar"],
        "酒吧": ["bar district"],
        "工厂": ["factory"],
        "仓储": ["warehouse"],
        "交通": ["transit hub"],
    },
    "atmosphere": {
        "安静": ["quiet", "peaceful"],
        "热闹": ["lively", "bustling"],
        "温馨": ["cozy", "warm"],
        "冷峻": ["cold", "stark"],
        "夜景": ["night view", "neon"],
        "霓虹": ["neon lights"],
        "雾气": ["foggy", "misty"],
        "雨天": ["rainy"],
        "黄昏": ["dusk", "golden hour"],
        "晨光": ["morning light"],
        "破败": ["decaying", "derelict"],
        "脏乱": ["gritty"],
    },
}


def parse(description: str) -> Dict[str, List[str]]:
    out: Dict[str, List[str]] = {dim: [] for dim in LEXICON}
    for dim, words in LEXICON.items():
        for cn in sorted(words.keys(), key=len, reverse=True):
            if cn in description:
                if cn not in out[dim]:
                    out[dim].append(cn)
    return out


def expand(parsed: Dict[str, List[str]]) -> Dict[str, List[str]]:
    expanded: Dict[str, List[str]] = {}
    for dim, hits in parsed.items():
        terms: List[str] = []
        for cn in hits:
            terms.extend(LEXICON[dim][cn])
        expanded[dim] = terms
    return expanded


def collect_seed_terms(description: str, expanded: Dict[str, List[str]]) -> List[str]:
    """Collect normalized English seed terms from parsed lexicon + raw text."""
    out: List[str] = []
    for terms in expanded.values():
        out.extend(terms)

    ascii_phrase = re.sub(r"[^A-Za-z0-9\s-]", " ", description).lower()
    ascii_phrase = re.sub(r"\s+", " ", ascii_phrase).strip()
    if ascii_phrase:
        out.append(ascii_phrase)
        out.extend([t for t in ascii_phrase.split() if len(t) >= 3])

    seen = set()
    deduped: List[str] = []
    for term in out:
        t = term.strip()
        if not t:
            continue
        key = t.lower()
        if key in seen:
            continue
        seen.add(key)
        deduped.append(t)
    return deduped

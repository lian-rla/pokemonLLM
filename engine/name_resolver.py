"""
한국어 이름 → 내부 영문 키 변환 모듈.
포켓몬/기술은 DB에서 매핑을 로드하고, 도구는 정적 매핑을 사용한다.
"""
import functools
import json
from pathlib import Path
from engine.mega import MEGA_STONE_MAP

DATA_DIR = Path(__file__).parent.parent / "data"

# 도구: 정적 매핑 (챔피언스 사용 가능 전체)
# 메가스톤 한국어→영문 매핑 (engine/mega.py 기반 자동 생성)
_MEGA_STONE_KO_TO_EN: dict[str, str] = {
    data["name_ko"]: stone_en
    for stone_en, data in MEGA_STONE_MAP.items()
}

ITEM_KO_TO_EN: dict[str, str] = {
    **_MEGA_STONE_KO_TO_EN,
    "먹다남은음식": "leftovers",
    "시트러스열매": "sitrus-berry",
    "룸열매": "lum-berry",
    "스카프": "choice-scarf",
    "왕의징표석": "kings-rock",
    "빠른발톱": "quick-claw",
    "집중띠": "focus-band",
    "숯": "charcoal",
    "신비의물방울": "mystic-water",
    "기적의씨앗": "miracle-seed",
    "자석": "magnet",
    "뾰족한이빨": "sharp-beak",
    "독바늘": "poison-barb",
    "부드러운모래": "soft-sand",
    "단단한돌": "hard-stone",
    "은빛가루": "silver-powder",
    "검은벨트": "black-belt",
    "저주의부적": "spell-tag",
    "뒤틀린숟가락": "twisted-spoon",
    "얼음바위": "never-melt-ice",
    "용의이빨": "dragon-fang",
    "검은안경": "black-glasses",
    "금속코트": "metal-coat",
    "요정깃털": "fairy-feather",
    # 약점 경감 열매
    "야체열매": "yache-berry",
    "바코열매": "passho-berry",
    "용의열매": "haban-berry",
    "타포열매": "chople-berry",
    "로셀열매": "rindo-berry",
    "코코열매": "occa-berry",
    "올리열매": "colbur-berry",
    "키야열매": "kasib-berry",
    "치리열매": "charti-berry",
    "샤무열매": "shuca-berry",
    "와칸열매": "wacan-berry",
    "파봐열매": "payapa-berry",
    "타마토열매": "tanga-berry",
    "초코열매": "chilan-berry",
    "바리열매": "babiri-berry",
    "로시열매": "roseli-berry",
    "케이열매": "coba-berry",
    "나모열매": "nanum-berry",
    # 기타 도구
    "기합의띠": "focus-sash",
    "초점렌즈": "zoom-lens",
}


@functools.lru_cache(maxsize=1)
def _pokemon_ko_map() -> dict[str, str]:
    path = DATA_DIR / "pokemon" / "pokemon_db.json"
    if not path.exists():
        return {}
    raw = json.loads(path.read_text(encoding="utf-8"))
    result: dict[str, str] = {}
    for p in raw:
        ko = p.get("name_ko")
        en = p.get("name_en", "").lower().replace(" ", "-")
        if not ko or not en:
            continue
        # 기존에 같은 한국어 이름이 있으면 메가폼보다 기본폼 우선
        if ko in result and (en.endswith("-mega") or p.get("is_mega")):
            continue
        result[ko] = en
    return result


@functools.lru_cache(maxsize=1)
def _move_ko_map() -> dict[str, str]:
    path = DATA_DIR / "moves" / "moves_db.json"
    if not path.exists():
        return {}
    raw = json.loads(path.read_text(encoding="utf-8"))
    return {
        m["name_ko"]: m["name_en"].lower().replace(" ", "-")
        for m in raw if m.get("name_ko") and m.get("name_en")
    }


@functools.lru_cache(maxsize=1)
def _ability_ko_map() -> dict[str, str]:
    path = DATA_DIR / "abilities" / "abilities_db.json"
    if not path.exists():
        return {}
    raw = json.loads(path.read_text(encoding="utf-8"))
    return {
        a["name_ko"]: a["name_en"].lower().replace(" ", "-")
        for a in raw if a.get("name_ko") and a.get("name_en")
    }


def normalize_pokemon(name: str) -> str:
    """한국어 또는 영문 포켓몬 이름을 내부 영문 키(소문자 하이픈)로 변환."""
    if not name:
        return ""
    ko_map = _pokemon_ko_map()
    if name in ko_map:
        return ko_map[name]
    return name.lower().replace(" ", "-")


def normalize_move(name: str) -> str:
    """한국어 또는 영문 기술 이름을 내부 영문 키(소문자 하이픈)로 변환."""
    if not name:
        return ""
    ko_map = _move_ko_map()
    if name in ko_map:
        return ko_map[name]
    return name.lower().replace(" ", "-")


def normalize_item(name: str) -> str:
    """한국어 또는 영문 도구 이름을 내부 영문 키(소문자 하이픈)로 변환."""
    if not name:
        return ""
    if name in ITEM_KO_TO_EN:
        return ITEM_KO_TO_EN[name]
    return name.lower().replace(" ", "-")


def normalize_ability(name: str) -> str:
    """한국어 또는 영문 특성 이름을 내부 영문 키(소문자 하이픈)로 변환."""
    if not name:
        return ""
    ko_map = _ability_ko_map()
    if name in ko_map:
        return ko_map[name]
    return name.lower().replace(" ", "-")

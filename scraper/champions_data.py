"""
포켓몬 챔피언스 사용 가능 포켓몬/기술/도구/특성 데이터를 수집하는 스크래퍼.
데이터 소스:
  - 종족값/타입/특성: PokeAPI
  - 챔피언스 전용 기술/특성 한국어 정보: smartnuo.com
  - 포켓몬 목록: op.gg (Bulbapedia 폴백 실패 시)
"""
import json
import time
import functools
import re
import requests
from pathlib import Path
from bs4 import BeautifulSoup

DATA_DIR = Path(__file__).parent.parent / "data"
POKEAPI_BASE = "https://pokeapi.co/api/v2"
SMARTNUO_BASE = "https://smartnuo.com"
HEADERS = {"User-Agent": "pokemon-champions-analyzer/1.0 (educational project)"}
SMARTNUO_HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                  "(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
}

# 타입 이름 영→한 매핑
TYPE_KO: dict[str, str] = {
    "normal": "노말", "fire": "불꽃", "water": "물", "electric": "전기",
    "grass": "풀", "ice": "얼음", "fighting": "격투", "poison": "독",
    "ground": "땅", "flying": "비행", "psychic": "에스퍼", "bug": "벌레",
    "rock": "바위", "ghost": "고스트", "dragon": "드래곤", "dark": "악",
    "steel": "강철", "fairy": "페어리",
}

STAT_MAP = {
    "hp": "hp", "attack": "attack", "defense": "defense",
    "special-attack": "sp_attack", "special-defense": "sp_defense", "speed": "speed",
}


# ──────────────────────────────────────────────
# 공통 fetch 헬퍼
# ──────────────────────────────────────────────

def fetch_json(url: str, params: dict | None = None, headers: dict | None = None) -> dict | list:
    time.sleep(0.3)
    res = requests.get(url, params=params, headers=headers or HEADERS, timeout=15)
    res.raise_for_status()
    return res.json()


def fetch_html(url: str) -> BeautifulSoup:
    time.sleep(0.5)
    res = requests.get(url, headers=HEADERS, timeout=10)
    res.raise_for_status()
    return BeautifulSoup(res.text, "lxml")


# ──────────────────────────────────────────────
# smartnuo.com API
# ──────────────────────────────────────────────

@functools.lru_cache(maxsize=1)
def _smartnuo_ability_map() -> dict[str, dict]:
    """smartnuo.com 특성 전체를 한 번만 가져와 캐시한다. (en → {name_ko, description_ko})"""
    try:
        data = fetch_json(f"{SMARTNUO_BASE}/api/ability", headers=SMARTNUO_HEADERS)
        return {
            item["en"]: {
                "name_ko": item.get("kr", item["en"]),
                "description_ko": item.get("text_kr", ""),
            }
            for item in data if item.get("en")
        }
    except Exception as e:
        print(f"  [smartnuo 특성 로드 실패] {e}")
        return {}


def fetch_smartnuo_champions_moves(pokemon_en: str) -> list[dict]:
    """smartnuo.com에서 해당 포켓몬의 챔피언스 전용 기술 목록을 가져온다."""
    try:
        data = fetch_json(
            f"{SMARTNUO_BASE}/api/pokemon_move",
            params={"pokemon_name": pokemon_en},
            headers=SMARTNUO_HEADERS,
        )
        moves = []
        seen = set()
        for m in data:
            if m.get("version_group") != "Pokemon Champions":
                continue
            name_en = m.get("move_name", "")
            if not name_en or name_en in seen:
                continue
            seen.add(name_en)
            moves.append({
                "name_en": name_en,
                "name_ko": m.get("move_kr", name_en),
                "type": m.get("type_kr", "노말"),
                "category": m.get("damage_class", "변화"),
                "power": m.get("power"),
                "accuracy": m.get("accuracy"),
                "pp": m.get("pp") or 0,
                "priority": 0,
            })
        return moves
    except Exception as e:
        print(f"  [smartnuo 기술 오류] {pokemon_en}: {e}")
        return []


# ──────────────────────────────────────────────
# 챔피언스 포켓몬 목록 수집
# ──────────────────────────────────────────────

CHAMPIONS_POKEMON_URL = "https://bulbapedia.bulbagarden.net/wiki/List_of_Pok%C3%A9mon_in_Pok%C3%A9mon_Champions"


def scrape_champions_pokemon_list() -> list[str]:
    """챔피언스 등장 포켓몬 영문명 목록을 수집.
    smartnuo.com /api/pokemon 전체 목록을 기반으로 하며,
    각 포켓몬이 챔피언스 기술을 가지는지로 필터링한다.
    """
    try:
        print("smartnuo.com에서 전체 포켓몬 목록 로드 중...")
        data = fetch_json(f"{SMARTNUO_BASE}/api/pokemon", headers=SMARTNUO_HEADERS)
        all_names = [p["en"] for p in data if p.get("en")]
        print(f"  전체 {len(all_names)}마리 확인 → 챔피언스 수록 여부 체크 중 (수 분 소요)...")
        return all_names
    except Exception as e:
        print(f"  smartnuo 목록 로드 실패: {e}")
        return _scrape_opgg_pokedex_list()


def _scrape_opgg_pokedex_list() -> list[str]:
    """op.gg 포켓몬 챔피언스 도감에서 사용 가능 포켓몬 목록을 수집 (폴백용)."""
    print("op.gg pokedex에서 챔피언스 포켓몬 목록 수집 중...")
    try:
        res = requests.get(
            "https://op.gg/pokemon-champions/pokedex",
            headers=SMARTNUO_HEADERS, timeout=20,
        )
        res.raise_for_status()
        soup = BeautifulSoup(res.text, "lxml")
        links = soup.find_all("a", href=re.compile(r"/pokemon-champions/pokedex/[^/]+$"))
        names = list(dict.fromkeys(
            a["href"].split("/pokedex/")[-1].lower() for a in links
        ))
        if names:
            print(f"  op.gg에서 {len(names)}마리 수집 완료")
            return names
    except Exception as e:
        print(f"  op.gg 접근 실패: {e}")

    print("  [경고] 포켓몬 목록을 가져오지 못했습니다.")
    return []


# ──────────────────────────────────────────────
# PokeAPI에서 포켓몬 기본 데이터 수집
# ──────────────────────────────────────────────

def fetch_pokemon_data(name_en: str) -> dict | None:
    """PokeAPI로 종족값/타입/특성, smartnuo로 챔피언스 기술을 가져온다.
    챔피언스 기술이 없는 포켓몬은 None 반환 (PokeAPI 호출 생략).
    """
    # 챔피언스 수록 여부를 먼저 확인 (PokeAPI 불필요 호출 방지)
    champions_moves = fetch_smartnuo_champions_moves(name_en)
    if not champions_moves:
        return None  # 챔피언스 미수록

    try:
        data = fetch_json(f"{POKEAPI_BASE}/pokemon/{name_en}")

        # 한국어 이름 (PokeAPI species 대신 smartnuo /api/pokemon에서 가져옴)
        name_ko = name_en
        try:
            species = fetch_json(f"{POKEAPI_BASE}/pokemon-species/{data['species']['name']}")
            for entry in species.get("names", []):
                if entry["language"]["name"] == "ko":
                    name_ko = entry["name"]
                    break
        except Exception:
            pass  # 한국어 이름 없어도 계속 진행

        # 종족값
        stats = {}
        for s in data["stats"]:
            key = STAT_MAP.get(s["stat"]["name"])
            if key:
                stats[key] = s["base_stat"]

        # 타입
        types = [TYPE_KO.get(t["type"]["name"], t["type"]["name"]) for t in data["types"]]

        # 특성 (한국어 이름/설명은 smartnuo에서 보강)
        ability_map = _smartnuo_ability_map()
        abilities = []
        for a in data["abilities"]:
            en = a["ability"]["name"]
            smartnuo = ability_map.get(en, {})
            abilities.append({
                "name_en": en,
                "name_ko": smartnuo.get("name_ko", en),
                "is_hidden": a["is_hidden"],
                "description_ko": smartnuo.get("description_ko", ""),
            })

        move_names = [m["name_en"] for m in champions_moves]

        return {
            "id": data["id"],
            "name_ko": name_ko,
            "name_en": name_en,
            "types": types,
            "base_stats": stats,
            "abilities": abilities,
            "learnable_moves": move_names,
            "champions_moves": champions_moves,
        }
    except Exception as e:
        print(f"  [오류] {name_en}: {e}")
        return None


# ──────────────────────────────────────────────
# DB 구축 함수
# ──────────────────────────────────────────────

def build_pokemon_db(limit: int = 0) -> None:
    """챔피언스 포켓몬 전체 DB를 data/pokemon/pokemon_db.json으로 저장."""
    out_path = DATA_DIR / "pokemon" / "pokemon_db.json"
    out_path.parent.mkdir(parents=True, exist_ok=True)

    existing: dict[str, dict] = {}
    if out_path.exists():
        existing = {p["name_en"]: p for p in json.loads(out_path.read_text(encoding="utf-8"))}

    pokemon_list = scrape_champions_pokemon_list()
    if limit:
        pokemon_list = pokemon_list[:limit]

    from engine.mega import MEGA_STONE_MAP
    mega_forms = {v["mega_form"] for v in MEGA_STONE_MAP.values()}

    total = len(pokemon_list)
    results = list(existing.values())
    skipped = 0
    checked = 0
    found = 0

    for i, name in enumerate(pokemon_list, 1):
        if name in existing:
            skipped += 1
            continue
        # 메가 폼은 build_mega_forms_db에서 처리 → 여기서 스킵
        if name in mega_forms or name.startswith("mega-"):
            skipped += 1
            continue

        checked += 1
        if checked % 50 == 0:
            print(f"  [{i}/{total}] 체크 중... (챔피언스 수록 {found}마리 발견)")

        pdata = fetch_pokemon_data(name)
        if pdata:
            found += 1
            print(f"  + [{found}] {pdata['name_ko']} ({name})")
            results.append(pdata)
            if len(results) % 10 == 0:
                out_path.write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")

    out_path.write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"완료: {len(results)}마리 저장 (신규 {found}마리, {skipped}마리 스킵) → {out_path}")


def build_moves_db(pokemon_db_path: Path | None = None) -> None:
    """포켓몬 DB의 champions_moves를 집계해 기술 DB를 구축한다.
    smartnuo.com 기준이므로 한국어 이름/타입/분류가 포함된다.
    """
    out_path = DATA_DIR / "moves" / "moves_db.json"
    out_path.parent.mkdir(parents=True, exist_ok=True)

    if pokemon_db_path is None:
        pokemon_db_path = DATA_DIR / "pokemon" / "pokemon_db.json"

    if not pokemon_db_path.exists():
        print("포켓몬 DB가 없습니다. 먼저 build_pokemon_db()를 실행하세요.")
        return

    pokemon_list = json.loads(pokemon_db_path.read_text(encoding="utf-8"))

    moves_map: dict[str, dict] = {}
    for p in pokemon_list:
        for move in p.get("champions_moves", []):
            name_en = move.get("name_en", "")
            if name_en and name_en not in moves_map:
                moves_map[name_en] = move

    results = list(moves_map.values())
    out_path.write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"기술 DB 저장 완료: {len(results)}개 → {out_path}")


def build_mega_forms_db(pokemon_db_path: Path | None = None) -> None:
    """메가 폼 종족값을 PokeAPI에서 가져와 포켓몬 DB에 추가한다."""
    if pokemon_db_path is None:
        pokemon_db_path = DATA_DIR / "pokemon" / "pokemon_db.json"

    if not pokemon_db_path.exists():
        print("포켓몬 DB가 없습니다. 먼저 build_pokemon_db()를 실행하세요.")
        return

    from engine.mega import MEGA_STONE_MAP

    existing = json.loads(pokemon_db_path.read_text(encoding="utf-8"))
    existing_names = {p["name_en"] for p in existing}
    results = list(existing)
    added = 0

    for stone_en, stone_data in MEGA_STONE_MAP.items():
        mega_form = stone_data["mega_form"]
        if mega_form in existing_names:
            continue

        print(f"  메가 폼 수집: {mega_form}...")
        try:
            data = fetch_json(f"{POKEAPI_BASE}/pokemon/{mega_form}")
            stats = {}
            for s in data["stats"]:
                key = STAT_MAP.get(s["stat"]["name"])
                if key:
                    stats[key] = s["base_stat"]
            types = [TYPE_KO.get(t["type"]["name"], t["type"]["name"]) for t in data["types"]]
            results.append({
                "id": data["id"],
                "name_ko": stone_data["name_ko"],
                "name_en": mega_form,
                "types": types,
                "base_stats": stats,
                "abilities": [],
                "learnable_moves": [],
                "champions_moves": [],
                "is_mega": True,
            })
            existing_names.add(mega_form)
            added += 1
        except Exception as e:
            print(f"  [오류] {mega_form}: {e}")

    pokemon_db_path.write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"메가 폼 DB 저장 완료: {added}종 추가 → {pokemon_db_path}")


def build_abilities_db() -> None:
    """smartnuo.com에서 챔피언스 특성 한국어 정보를 수집해 저장한다."""
    out_path = DATA_DIR / "abilities" / "abilities_db.json"
    out_path.parent.mkdir(parents=True, exist_ok=True)

    ability_map = _smartnuo_ability_map()
    results = [
        {"name_en": en, "name_ko": v["name_ko"], "description_ko": v["description_ko"]}
        for en, v in ability_map.items()
    ]
    out_path.write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"특성 DB 저장 완료: {len(results)}개 → {out_path}")


# ──────────────────────────────────────────────
# 도구 목록 (수동 정의)
# ──────────────────────────────────────────────

CHAMPIONS_ITEMS: list[dict] = [
    # 회복류
    {"name_ko": "먹다남은음식", "name_en": "leftovers", "category": "recovery",
     "effect": "매 턴 종료 시 최대 HP의 1/16 회복"},
    {"name_ko": "시트러스열매", "name_en": "sitrus-berry", "category": "recovery",
     "effect": "HP가 절반 이하가 되면 최대 HP의 1/4 회복"},
    {"name_ko": "룸열매", "name_en": "lum-berry", "category": "recovery",
     "effect": "상태이상(독/마비/화상/잠듦/얼음/혼란) 발생 시 즉시 회복"},
    # 능력치 부스트류
    {"name_ko": "스카프", "name_en": "choice-scarf", "category": "stat_boost",
     "effect": "속도 1.5배 상승, 처음 선택한 기술만 사용 가능"},
    # 우선도/생존류
    {"name_ko": "왕의징표석", "name_en": "kings-rock", "category": "misc",
     "effect": "공격 기술 사용 시 10% 확률로 상대를 풀죽게 함"},
    {"name_ko": "빠른발톱", "name_en": "quick-claw", "category": "misc",
     "effect": "20% 확률로 기술 우선도 +1"},
    {"name_ko": "집중띠", "name_en": "focus-band", "category": "misc",
     "effect": "기절할 뻔한 공격을 10% 확률로 HP 1로 버팀"},
    # 타입 강화류 (20% 부스트)
    {"name_ko": "숯", "name_en": "charcoal", "category": "power_boost",
     "effect": "불꽃 타입 기술 위력 20% 상승"},
    {"name_ko": "신비의물방울", "name_en": "mystic-water", "category": "power_boost",
     "effect": "물 타입 기술 위력 20% 상승"},
    {"name_ko": "기적의씨앗", "name_en": "miracle-seed", "category": "power_boost",
     "effect": "풀 타입 기술 위력 20% 상승"},
    {"name_ko": "자석", "name_en": "magnet", "category": "power_boost",
     "effect": "전기 타입 기술 위력 20% 상승"},
    {"name_ko": "뾰족한이빨", "name_en": "sharp-beak", "category": "power_boost",
     "effect": "비행 타입 기술 위력 20% 상승"},
    {"name_ko": "독바늘", "name_en": "poison-barb", "category": "power_boost",
     "effect": "독 타입 기술 위력 20% 상승"},
    {"name_ko": "부드러운모래", "name_en": "soft-sand", "category": "power_boost",
     "effect": "땅 타입 기술 위력 20% 상승"},
    {"name_ko": "단단한돌", "name_en": "hard-stone", "category": "power_boost",
     "effect": "바위 타입 기술 위력 20% 상승"},
    {"name_ko": "은빛가루", "name_en": "silver-powder", "category": "power_boost",
     "effect": "벌레 타입 기술 위력 20% 상승"},
    {"name_ko": "검은벨트", "name_en": "black-belt", "category": "power_boost",
     "effect": "격투 타입 기술 위력 20% 상승"},
    {"name_ko": "저주의부적", "name_en": "spell-tag", "category": "power_boost",
     "effect": "고스트 타입 기술 위력 20% 상승"},
    {"name_ko": "뒤틀린숟가락", "name_en": "twisted-spoon", "category": "power_boost",
     "effect": "에스퍼 타입 기술 위력 20% 상승"},
    {"name_ko": "얼음바위", "name_en": "never-melt-ice", "category": "power_boost",
     "effect": "얼음 타입 기술 위력 20% 상승"},
    {"name_ko": "용의이빨", "name_en": "dragon-fang", "category": "power_boost",
     "effect": "드래곤 타입 기술 위력 20% 상승"},
    {"name_ko": "검은안경", "name_en": "black-glasses", "category": "power_boost",
     "effect": "악 타입 기술 위력 20% 상승"},
    {"name_ko": "금속코트", "name_en": "metal-coat", "category": "power_boost",
     "effect": "강철 타입 기술 위력 20% 상승"},
    {"name_ko": "요정깃털", "name_en": "fairy-feather", "category": "power_boost",
     "effect": "페어리 타입 기술 위력 20% 상승"},
    # 타입 방어 열매 (약점 피해 50% 경감, 1회용)
    {"name_ko": "야체열매", "name_en": "yache-berry", "category": "defense",
     "effect": "얼음 타입 기술의 약점 피해 50% 경감 (1회)"},
    {"name_ko": "바코열매", "name_en": "passho-berry", "category": "defense",
     "effect": "물 타입 기술의 약점 피해 50% 경감 (1회)"},
    {"name_ko": "용의열매", "name_en": "haban-berry", "category": "defense",
     "effect": "드래곤 타입 기술의 약점 피해 50% 경감 (1회)"},
    {"name_ko": "타포열매", "name_en": "chople-berry", "category": "defense",
     "effect": "격투 타입 기술의 약점 피해 50% 경감 (1회)"},
    {"name_ko": "로셀열매", "name_en": "rindo-berry", "category": "defense",
     "effect": "풀 타입 기술의 약점 피해 50% 경감 (1회)"},
    {"name_ko": "코코열매", "name_en": "occa-berry", "category": "defense",
     "effect": "불꽃 타입 기술의 약점 피해 50% 경감 (1회)"},
    {"name_ko": "올리열매", "name_en": "colbur-berry", "category": "defense",
     "effect": "악 타입 기술의 약점 피해 50% 경감 (1회)"},
    {"name_ko": "키야열매", "name_en": "kasib-berry", "category": "defense",
     "effect": "고스트 타입 기술의 약점 피해 50% 경감 (1회)"},
    {"name_ko": "치리열매", "name_en": "charti-berry", "category": "defense",
     "effect": "바위 타입 기술의 약점 피해 50% 경감 (1회)"},
    {"name_ko": "샤무열매", "name_en": "shuca-berry", "category": "defense",
     "effect": "땅 타입 기술의 약점 피해 50% 경감 (1회)"},
    {"name_ko": "와칸열매", "name_en": "wacan-berry", "category": "defense",
     "effect": "전기 타입 기술의 약점 피해 50% 경감 (1회)"},
    {"name_ko": "파봐열매", "name_en": "payapa-berry", "category": "defense",
     "effect": "에스퍼 타입 기술의 약점 피해 50% 경감 (1회)"},
    {"name_ko": "타마토열매", "name_en": "tanga-berry", "category": "defense",
     "effect": "벌레 타입 기술의 약점 피해 50% 경감 (1회)"},
    {"name_ko": "초코열매", "name_en": "chilan-berry", "category": "defense",
     "effect": "노말 타입 기술의 약점 피해 50% 경감 (1회)"},
    {"name_ko": "바리열매", "name_en": "babiri-berry", "category": "defense",
     "effect": "강철 타입 기술의 약점 피해 50% 경감 (1회)"},
    {"name_ko": "로시열매", "name_en": "roseli-berry", "category": "defense",
     "effect": "페어리 타입 기술의 약점 피해 50% 경감 (1회)"},
    {"name_ko": "케이열매", "name_en": "coba-berry", "category": "defense",
     "effect": "비행 타입 기술의 약점 피해 50% 경감 (1회)"},
    {"name_ko": "나모열매", "name_en": "nanum-berry", "category": "defense",
     "effect": "독 타입 기술의 약점 피해 50% 경감 (1회)"},
]


def build_items_db() -> None:
    out_path = DATA_DIR / "items" / "items_db.json"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(CHAMPIONS_ITEMS, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"도구 DB 저장 완료: {len(CHAMPIONS_ITEMS)}종 → {out_path}")


if __name__ == "__main__":
    import sys
    cmd = sys.argv[1] if len(sys.argv) > 1 else "all"
    if cmd in ("pokemon", "all"):
        build_pokemon_db()
    if cmd in ("items", "all"):
        build_items_db()
    if cmd in ("moves", "all"):
        build_moves_db()
    if cmd in ("abilities", "all"):
        build_abilities_db()

"""
포켓몬 챔피언스 랭커 파티 수집 스크래퍼.
데이터 소스:
  1. op.gg/pokemon-champions/replica-teams  (랭커 공개 팀, 메인 소스)
  2. pokebase.app/pokemon-champions/teams  (커뮤니티 공개 팀, 폴백)
  3. pkmnchamps.com                         (배틀 도구 + 공개 팀, 폴백)
"""
import json
import time
import re
import requests
from pathlib import Path
from bs4 import BeautifulSoup

DATA_DIR = Path(__file__).parent.parent / "data"
OUT_PATH = DATA_DIR / "ranker_teams" / "ranker_teams.json"
HEADERS = {"User-Agent": "pokemon-champions-analyzer/1.0 (educational project)"}

NATURE_MAP_EN_TO_KO = {
    "hardy": "무사", "lonely": "외로운", "brave": "용감", "adamant": "고집",
    "naughty": "개구쟁이", "bold": "성실", "docile": "얌전", "relaxed": "느긋",
    "impish": "장난꾸러기", "lax": "촐랑", "timid": "소심", "hasty": "성급",
    "serious": "무사", "jolly": "명랑", "naive": "덜렁", "modest": "수줍음",
    "mild": "변덕", "quiet": "차분", "bashful": "무사", "rash": "조심스러운",
    "calm": "신중", "gentle": "얌전", "sassy": "냉정", "careful": "겁쟁이",
    "quirky": "무사",
}


def fetch_html(url: str, retry: int = 3) -> BeautifulSoup | None:
    for attempt in range(retry):
        try:
            time.sleep(0.8)
            res = requests.get(url, headers=HEADERS, timeout=15)
            res.raise_for_status()
            return BeautifulSoup(res.text, "lxml")
        except Exception as e:
            print(f"  [재시도 {attempt+1}/{retry}] {url}: {e}")
    return None


# ──────────────────────────────────────────────
# Showdown 형식 파싱 (pkmnchamps.com 등에서 사용)
# ──────────────────────────────────────────────

def parse_showdown_text(text: str) -> list[dict]:
    """Pokemon Showdown 텍스트 형식으로 된 파티를 파싱한다."""
    members = []
    blocks = re.split(r"\n\s*\n", text.strip())
    for block in blocks:
        lines = [l.strip() for l in block.strip().splitlines() if l.strip()]
        if not lines:
            continue
        member: dict = {"moves": []}
        # 첫 줄: 포켓몬명 @ 도구
        first = lines[0]
        if "@" in first:
            poke_part, item_part = first.split("@", 1)
            member["pokemon_name"] = poke_part.strip().split("(")[0].strip()
            member["item"] = item_part.strip()
        else:
            member["pokemon_name"] = first.strip().split("(")[0].strip()
            member["item"] = ""

        for line in lines[1:]:
            if line.startswith("Ability:"):
                member["ability"] = line.split(":", 1)[1].strip()
            elif line.startswith("EVs:"):
                member["evs_raw"] = line.split(":", 1)[1].strip()
                member["evs"] = _parse_evs(member["evs_raw"])
            elif line.startswith("Nature") or line.endswith("Nature"):
                nature_en = line.replace("Nature", "").strip().lower()
                member["nature"] = NATURE_MAP_EN_TO_KO.get(nature_en, nature_en)
            elif line.startswith("-"):
                move = line.lstrip("- ").strip()
                if move:
                    member["moves"].append(move)

        if member.get("pokemon_name") and member.get("moves"):
            members.append(member)
    return members


def _parse_evs(evs_str: str) -> dict:
    ev = {"hp": 0, "attack": 0, "defense": 0, "sp_attack": 0, "sp_defense": 0, "speed": 0}
    stat_map = {"HP": "hp", "Atk": "attack", "Def": "defense",
                "SpA": "sp_attack", "SpD": "sp_defense", "Spe": "speed"}
    for part in evs_str.split("/"):
        part = part.strip()
        match = re.match(r"(\d+)\s+(\w+)", part)
        if match:
            val, stat = int(match.group(1)), match.group(2)
            key = stat_map.get(stat)
            if key:
                ev[key] = val
    return ev


# ──────────────────────────────────────────────
# op.gg/pokemon-champions/replica-teams 수집
# ──────────────────────────────────────────────

OPGG_BASE = "https://op.gg"
OPGG_LIST_URL = f"{OPGG_BASE}/pokemon-champions/replica-teams"
OPGG_HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                  "(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
    "Accept-Language": "ko-KR,ko;q=0.9,en;q=0.8",
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
}


def fetch_html_opgg(url: str, retry: int = 3) -> BeautifulSoup | None:
    for attempt in range(retry):
        try:
            time.sleep(1.0)
            res = requests.get(url, headers=OPGG_HEADERS, timeout=20)
            res.raise_for_status()
            return BeautifulSoup(res.text, "lxml")
        except Exception as e:
            print(f"  [재시도 {attempt+1}/{retry}] {url}: {e}")
    return None




OPGG_STAT_LABEL_MAP = {
    "HP": "hp", "Atk": "attack", "Def": "defense",
    "Sp.Atk": "sp_attack", "Sp.Def": "sp_defense", "Spd": "speed",
}


def _parse_opgg_evs(soup: BeautifulSoup) -> list[dict]:
    """op.gg 상세 페이지에서 포켓몬별 EV를 파싱한다.
    각 스탯 블록은 gap-x-4 gap-y-1 div 안에 있고, EV는 text-orange-400 span에 있다.
    반환: 포켓몬 순서대로 EV dict 리스트 (없으면 빈 리스트)
    """
    stat_containers = soup.find_all(
        "div", class_=lambda c: c and "gap-x-4" in c and "gap-y-1" in c
    )
    result = []
    for container in stat_containers:
        evs = {"hp": 0, "attack": 0, "defense": 0, "sp_attack": 0, "sp_defense": 0, "speed": 0}
        rows = container.find_all(
            "div", class_=lambda c: c and "flex" in c and "items-center" in c
        )
        for row in rows:
            spans = row.find_all("span")
            if len(spans) < 3:
                continue
            label = spans[0].get_text(strip=True)
            key = OPGG_STAT_LABEL_MAP.get(label)
            if key:
                try:
                    evs[key] = int(spans[-1].get_text(strip=True))
                except ValueError:
                    pass
        # op.gg EV는 0~32 스케일이므로 calc_stat이 기대하는 0~252로 변환
        result.append({k: min(252, v * 8) for k, v in evs.items()})
    return result


def _parse_opgg_team_detail(soup: BeautifulSoup, team_id: str, player_name: str) -> dict | None:
    """op.gg 팀 상세 페이지에서 팀 정보를 파싱한다.
    성격(Nature)은 op.gg에서 제공하지 않아 기본값 '무사'로 설정된다.
    """
    # URL 패턴으로 포켓몬/특성/도구/기술 추출
    pokedex_links = soup.find_all("a", href=re.compile(r"/pokemon-champions/pokedex/[^/]+$"))
    ability_links = soup.find_all("a", href=re.compile(r"/pokemon-champions/abilities/[^/]+$"))
    item_links    = soup.find_all("a", href=re.compile(r"/pokemon-champions/items/[^/]+$"))
    move_links    = soup.find_all("a", href=re.compile(r"/pokemon-champions/moves/[^/]+$"))

    pokemon_names = [a["href"].split("/pokedex/")[-1] for a in pokedex_links]
    abilities     = [a["href"].split("/abilities/")[-1] for a in ability_links]
    items         = [a["href"].split("/items/")[-1]     for a in item_links]
    moves_flat    = [a["href"].split("/moves/")[-1]     for a in move_links]

    # 중복 제거하되 순서 유지 (포켓몬/특성/도구)
    def dedup_ordered(lst):
        seen, out = set(), []
        for x in lst:
            if x not in seen:
                seen.add(x)
                out.append(x)
        return out

    pokemon_names = dedup_ordered(pokemon_names)
    abilities     = dedup_ordered(abilities)
    items         = dedup_ordered(items)
    # 기술은 중복 허용 (같은 기술을 여러 포켓몬이 가질 수 있음)

    if not pokemon_names or len(pokemon_names) < 3:
        return None

    ev_list = _parse_opgg_evs(soup)

    members = []
    for i, poke_name in enumerate(pokemon_names[:6]):
        member_moves = moves_flat[i * 4: i * 4 + 4]
        if not member_moves:
            continue
        members.append({
            "pokemon_name": poke_name,
            "ability": abilities[i] if i < len(abilities) else "",
            "item":    items[i]     if i < len(items)     else "",
            "moves":   member_moves,
            "evs":     ev_list[i] if i < len(ev_list) else {
                "hp": 0, "attack": 0, "defense": 0,
                "sp_attack": 0, "sp_defense": 0, "speed": 0,
            },
            "nature":  "무사",
        })

    if len(members) < 3:
        return None

    return {
        "source":      "opgg",
        "player_name": player_name,
        "team_id":     team_id,
        "members":     members,
        "rating":      None,
    }


def scrape_opgg_teams(max_teams: int = 60) -> list[dict]:
    """op.gg replica-teams 페이지에서 팀을 수집한다."""
    print(f"op.gg 팀 수집 시작 (최대 {max_teams}팀)...")

    # 1. 목록 페이지에서 팀 ID + 플레이어명 수집
    list_soup = fetch_html_opgg(OPGG_LIST_URL)
    if not list_soup:
        print("  op.gg 목록 페이지 접근 실패")
        return []

    team_entries: list[tuple[str, str]] = []  # (team_id, player_name)
    seen_ids: set[str] = set()
    team_pattern = re.compile(r"^/pokemon-champions/replica-teams/([A-Z0-9]+)$")

    for a in list_soup.find_all("a", href=team_pattern):
        href = a.get("href", "")
        m = team_pattern.match(href)
        if not m:
            continue
        team_id = m.group(1)
        if team_id in seen_ids:
            continue
        seen_ids.add(team_id)
        # 작성자 이름 추출 (링크 텍스트에서 아이디 찾기)
        player_name = a.get_text(" ", strip=True).split()[-1] if a.get_text(strip=True) else team_id
        team_entries.append((team_id, player_name))

    print(f"  목록 페이지에서 {len(team_entries)}팀 ID 발견")

    # 2. 각 상세 페이지 파싱
    teams = []
    for team_id, player_name in team_entries[:max_teams]:
        url = f"{OPGG_BASE}/pokemon-champions/replica-teams/{team_id}"
        detail_soup = fetch_html_opgg(url)
        if not detail_soup:
            continue
        team = _parse_opgg_team_detail(detail_soup, team_id, player_name)
        if team:
            teams.append(team)
            safe_name = player_name.encode("cp949", errors="replace").decode("cp949")
            print(f"  [{len(teams)}] {team_id} ({safe_name}): "
                  f"{len(team['members'])}마리 파싱 완료")
        else:
            print(f"  [{team_id}] 파싱 실패 (데이터 부족)")

    print(f"op.gg 수집 완료: {len(teams)}팀")
    return teams


# ──────────────────────────────────────────────
# pokebase.app/pokemon-champions/teams 수집
# ──────────────────────────────────────────────

def scrape_pokebase_teams(max_pages: int = 5) -> list[dict]:
    """pokebase.app 커뮤니티 팀 목록을 수집한다."""
    teams = []
    base_url = "https://pokebase.app/pokemon-champions/teams"
    print(f"pokebase.app 팀 수집 시작 (최대 {max_pages}페이지)...")

    for page in range(1, max_pages + 1):
        url = f"{base_url}?page={page}" if page > 1 else base_url
        soup = fetch_html(url)
        if not soup:
            print(f"  페이지 {page} 접근 실패, 중단")
            break

        # 팀 카드/블록 탐색 (구조는 실제 페이지에 따라 조정 필요)
        team_blocks = soup.find_all("div", class_=re.compile(r"team|party", re.I))
        if not team_blocks:
            # 텍스트 형식 showdown export가 있는 경우
            pre_blocks = soup.find_all("pre")
            for pre in pre_blocks:
                text = pre.get_text()
                members = parse_showdown_text(text)
                if len(members) >= 3:
                    teams.append({
                        "source": "pokebase",
                        "members": members,
                        "player_name": None,
                        "rating": None,
                    })
            if not pre_blocks:
                print(f"  페이지 {page}: 팀 데이터 없음")
                break
            continue

        for block in team_blocks:
            pokemon_tags = block.find_all(attrs={"data-pokemon": True})
            if not pokemon_tags:
                continue
            members = []
            for tag in pokemon_tags:
                members.append({
                    "pokemon_name": tag.get("data-pokemon", ""),
                    "item": tag.get("data-item", ""),
                    "ability": tag.get("data-ability", ""),
                    "moves": [
                        tag.get(f"data-move{i}", "") for i in range(1, 5)
                        if tag.get(f"data-move{i}")
                    ],
                    "evs": {},
                    "nature": "무사",
                })
            if len(members) >= 3:
                teams.append({
                    "source": "pokebase",
                    "members": members,
                    "player_name": None,
                    "rating": None,
                })

        print(f"  페이지 {page}: {len(team_blocks)}개 블록 처리")

    print(f"pokebase.app 수집 완료: {len(teams)}팀")
    return teams


# ──────────────────────────────────────────────
# pkmnchamps.com 수집
# ──────────────────────────────────────────────

def scrape_pkmnchamps_teams() -> list[dict]:
    """pkmnchamps.com 공개 팀 데이터를 수집한다."""
    teams = []
    urls = [
        "https://www.pkmnchamps.com/teams",
        "https://www.pkmnchamps.com/rankings",
    ]
    print("pkmnchamps.com 팀 수집 시작...")

    for url in urls:
        soup = fetch_html(url)
        if not soup:
            continue

        # Showdown export 형식 찾기
        for pre in soup.find_all("pre"):
            text = pre.get_text()
            members = parse_showdown_text(text)
            if len(members) >= 3:
                teams.append({
                    "source": "pkmnchamps",
                    "members": members,
                    "player_name": None,
                    "rating": None,
                })

        # 구조화된 팀 카드 형식 찾기
        for card in soup.find_all(class_=re.compile(r"team-card|build-card|party", re.I)):
            pokemon_items = card.find_all(class_=re.compile(r"pokemon|poke-slot", re.I))
            if len(pokemon_items) >= 3:
                members = []
                for item in pokemon_items:
                    name = item.get("data-name") or item.find(class_=re.compile(r"name", re.I))
                    if name:
                        members.append({
                            "pokemon_name": name if isinstance(name, str) else name.get_text(strip=True),
                            "item": "", "ability": "", "moves": [], "evs": {}, "nature": "무사",
                        })
                if len(members) >= 3:
                    teams.append({
                        "source": "pkmnchamps",
                        "members": members,
                        "player_name": None,
                        "rating": None,
                    })

    print(f"pkmnchamps.com 수집 완료: {len(teams)}팀")
    return teams


# ──────────────────────────────────────────────
# Showdown 텍스트 파일 직접 임포트
# ──────────────────────────────────────────────

def import_from_showdown_file(file_path: str, player_name: str | None = None) -> list[dict]:
    """
    Showdown 형식 텍스트 파일에서 랭커 팀을 임포트한다.

    파일 형식 예시 (팀 구분: 빈 줄 두 개 또는 '---'):
        Garchomp @ Rocky Helmet
        Ability: Rough Skin
        EVs: 252 Atk / 4 Def / 252 Spe
        Jolly Nature
        - Earthquake
        - Dragon Claw
        - Stone Edge
        - Swords Dance

        Greninja @ Mystic Water
        ...
    """
    text = Path(file_path).read_text(encoding="utf-8")

    # '---' 구분자를 빈 줄 두 개로 통일
    text = re.sub(r"\n---+\n", "\n\n\n", text)

    members = parse_showdown_text(text)
    if not members:
        print(f"  [경고] {file_path}: 파싱된 포켓몬이 없습니다.")
        return []

    # 멤버 3~6마리 단위로 팀 분할
    teams = []
    chunk_size = 6
    for i in range(0, len(members), chunk_size):
        chunk = members[i:i + chunk_size]
        if len(chunk) >= 3:
            teams.append({
                "source": "manual",
                "player_name": player_name or Path(file_path).stem,
                "members": chunk,
                "rating": None,
            })

    print(f"  {file_path}: {len(teams)}팀 ({len(members)}마리) 파싱 완료")
    return teams


def import_from_showdown_dir(dir_path: str = "ranker_data") -> list[dict]:
    """
    ranker_data/ 폴더 안의 모든 .txt 파일을 Showdown 형식으로 읽어 임포트한다.
    각 파일이 하나의 랭커 팀으로 처리된다.
    """
    folder = Path(dir_path)
    if not folder.exists():
        folder.mkdir(parents=True)
        print(f"  '{dir_path}' 폴더를 생성했습니다.")
        print(f"  이 폴더에 Showdown 형식 .txt 파일을 넣고 다시 실행하세요.")
        return []

    txt_files = list(folder.glob("*.txt"))
    if not txt_files:
        print(f"  '{dir_path}' 폴더에 .txt 파일이 없습니다.")
        return []

    all_teams = []
    for f in txt_files:
        all_teams += import_from_showdown_file(str(f), player_name=f.stem)
    return all_teams


# ──────────────────────────────────────────────
# 통합 수집 + 저장
# ──────────────────────────────────────────────

def build_ranker_teams_db(max_pages: int = 5) -> None:
    OUT_PATH.parent.mkdir(parents=True, exist_ok=True)

    existing: list[dict] = []
    if OUT_PATH.exists():
        existing = json.loads(OUT_PATH.read_text(encoding="utf-8"))

    teams = list(existing)

    # 1순위: op.gg (가장 신뢰할 수 있는 소스)
    opgg_teams = scrape_opgg_teams(max_teams=60)
    teams += opgg_teams

    # 폴백: 기존 스크래퍼 (실패해도 무시)
    if not opgg_teams:
        teams += scrape_pokebase_teams(max_pages)
        teams += scrape_pkmnchamps_teams()

    # ranker_data/ 폴더에서 수동 임포트
    manual_teams = import_from_showdown_dir("ranker_data")
    if manual_teams:
        teams += manual_teams

    # 중복 제거 (팀 구성 기준)
    seen: set[str] = set()
    unique_teams = []
    for t in teams:
        key = ",".join(sorted(m.get("pokemon_name", "") for m in t.get("members", [])))
        if key not in seen:
            seen.add(key)
            unique_teams.append(t)

    OUT_PATH.write_text(json.dumps(unique_teams, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"랭커 팀 DB 저장 완료: {len(unique_teams)}팀 → {OUT_PATH}")


def load_ranker_teams() -> list[dict]:
    if not OUT_PATH.exists():
        return []
    return json.loads(OUT_PATH.read_text(encoding="utf-8"))


if __name__ == "__main__":
    build_ranker_teams_db()

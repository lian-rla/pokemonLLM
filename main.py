"""
포켓몬 챔피언스 파티 분석기 메인 CLI.

사용법:
  python main.py analyze     # 파티 입력 후 분석
  python main.py collect     # 데이터 수집 (최초 1회)
  python main.py rankers     # 랭커 팀 수집
"""
import json
import sys
from pathlib import Path

from engine.models import Team, PokemonBuild, EVSpread


# ──────────────────────────────────────────────
# 파티 입력 헬퍼
# ──────────────────────────────────────────────

def input_team_interactive() -> Team:
    print("\n=== 사용자 파티 입력 ===")
    print("포켓몬 6마리를 등록해주세요. (배틀 시 상대 파티를 보고 3마리를 자동 선출합니다)")
    members = []
    for i in range(1, 7):
        print(f"\n--- {i}번째 포켓몬 ---")
        name = input("포켓몬 이름 (영문 또는 한글): ").strip()
        ability = input("특성: ").strip()
        item = input("지닌 도구 (영문, 예: leftovers): ").strip()
        moves_input = input("기술 4개 (쉼표로 구분): ").strip()
        moves = [m.strip() for m in moves_input.split(",")][:4]
        nature = input("성격 (예: 무사, 명랑, 고집...): ").strip() or "무사"

        print("노력치 입력 (0~252, 합계 ≤508, 없으면 Enter)")
        evs = EVSpread(
            hp=int(input("  HP EV [0]: ").strip() or 0),
            attack=int(input("  공격 EV [0]: ").strip() or 0),
            defense=int(input("  방어 EV [0]: ").strip() or 0),
            sp_attack=int(input("  특공 EV [0]: ").strip() or 0),
            sp_defense=int(input("  특방 EV [0]: ").strip() or 0),
            speed=int(input("  속도 EV [0]: ").strip() or 0),
        )
        members.append(PokemonBuild(
            pokemon_name=name,
            ability=ability,
            item=item,
            moves=moves,
            evs=evs,
            nature=nature,
        ))

    return Team(members=members, source="user")


def input_team_from_json(path: str) -> Team:
    """JSON 파일에서 파티를 읽는다."""
    data = json.loads(Path(path).read_text(encoding="utf-8"))

    # op.gg 0-32 스케일 자동 감지: 모든 EV 값이 32 이하면 ×8 변환
    all_evs = [
        v for m in data["members"]
        for v in m.get("evs", {}).values()
        if isinstance(v, int)
    ]
    opgg_scale = bool(all_evs) and max(all_evs) <= 32

    members = []
    for m in data["members"]:
        evs_raw = m.get("evs", {})
        if opgg_scale:
            evs_raw = {k: min(252, v * 8) for k, v in evs_raw.items()}
        members.append(PokemonBuild(
            pokemon_name=m["pokemon_name"],
            ability=m.get("ability", ""),
            item=m.get("item", ""),
            moves=m["moves"],
            evs=EVSpread(**evs_raw),
            nature=m.get("nature", "무사"),
        ))
    return Team(members=members, source="user")


# ──────────────────────────────────────────────
# 커맨드 핸들러
# ──────────────────────────────────────────────

def cmd_collect():
    from scraper.champions_data import build_pokemon_db, build_items_db, build_moves_db, build_abilities_db, build_mega_forms_db
    print("=== 포켓몬/도구/기술/특성/메가폼 데이터 수집 시작 ===")
    build_pokemon_db()
    build_items_db()
    build_moves_db()
    build_abilities_db()
    build_mega_forms_db()
    print("\n데이터 수집 완료.")


def cmd_rankers():
    from scraper.ranker_teams import build_ranker_teams_db
    print("=== 랭커 파티 수집 시작 ===")
    build_ranker_teams_db()


def cmd_import(file_path: str | None = None):
    from scraper.ranker_teams import import_from_showdown_file, import_from_showdown_dir, load_ranker_teams, OUT_PATH
    import json

    OUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    existing = load_ranker_teams()

    if file_path:
        new_teams = import_from_showdown_file(file_path)
    else:
        new_teams = import_from_showdown_dir("ranker_data")

    if not new_teams:
        print("임포트할 팀이 없습니다.")
        return

    # 기존 팀과 합치고 중복 제거
    all_teams = existing + new_teams
    seen: set[str] = set()
    unique = []
    for t in all_teams:
        key = ",".join(sorted(m.get("pokemon_name", "") for m in t.get("members", [])))
        if key not in seen:
            seen.add(key)
            unique.append(t)

    OUT_PATH.write_text(json.dumps(unique, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"임포트 완료: {len(new_teams)}팀 추가 → 총 {len(unique)}팀 저장")


def cmd_analyze(team_json: str | None = None, n_sim: int = 200):
    from scraper.ranker_teams import load_ranker_teams
    from simulation.monte_carlo import simulate
    from analyzer.party_analyzer import analyze, load_pokemon_db_for_analysis

    # 파티 입력
    if team_json:
        user_team = input_team_from_json(team_json)
        print(f"JSON 파일에서 파티 로드: {team_json}")
    else:
        user_team = input_team_interactive()

    # 랭커 파티 로드
    ranker_teams = load_ranker_teams()
    if not ranker_teams:
        print("\n[경고] 랭커 파티 데이터가 없습니다. 먼저 'python main.py rankers'를 실행하세요.")
        print("샘플 랭커 파티로 테스트를 진행합니다.")
        ranker_teams = _get_sample_ranker_teams()

    print(f"\n랭커 파티 {len(ranker_teams)}팀 vs 사용자 파티, 팀당 {n_sim}회 시뮬레이션 시작...")

    # 시뮬레이션
    sim_result = simulate(user_team, ranker_teams, n_simulations=n_sim)

    # 결과 출력
    print("\n" + "=" * 50)
    print(f"전체 승률: {sim_result['overall_win_rate']*100:.1f}%")
    print(f"  {sim_result['wins']}승 {sim_result['losses']}패 {sim_result['draws']}무 / 총 {sim_result['total_battles']}회")
    print("=" * 50)

    # LLM 분석
    print("\nGemini AI 분석 중...")
    pokemon_db = load_pokemon_db_for_analysis()
    report = ""
    try:
        report = analyze(user_team, sim_result, pokemon_db, ranker_teams)
        print("\n" + "=" * 50)
        print("[ AI 파티 분석 리포트 ]")
        print("=" * 50)
        print(report)
    except Exception as e:
        print(f"\n[경고] AI 분석 실패: {e}")
        print("시뮬레이션 결과는 저장됩니다.")

    # 결과 저장
    out = {
        "user_team": [m.model_dump() for m in user_team.members],
        "simulation": sim_result,
        "analysis": report,
    }
    out_path = Path("results") / "last_analysis.json"
    out_path.parent.mkdir(exist_ok=True)
    out_path.write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\n결과 저장: {out_path}")


def _get_sample_ranker_teams() -> list[dict]:
    """랭커 데이터 없을 때 사용하는 샘플 파티."""
    return [
        {
            "source": "sample",
            "player_name": "Sample Ranker 1",
            "members": [
                {"pokemon_name": "garchomp", "ability": "rough-skin", "item": "rocky-helmet",
                 "moves": ["earthquake", "dragon-claw", "stone-edge", "swords-dance"],
                 "evs": {"hp": 0, "attack": 252, "defense": 0, "sp_attack": 0, "sp_defense": 4, "speed": 252},
                 "nature": "고집"},
                {"pokemon_name": "dragonite", "ability": "multiscale", "item": "lum-berry",
                 "moves": ["extreme-speed", "dragon-dance", "outrage", "fire-punch"],
                 "evs": {"hp": 4, "attack": 252, "defense": 0, "sp_attack": 0, "sp_defense": 0, "speed": 252},
                 "nature": "고집"},
                {"pokemon_name": "tyranitar", "ability": "sand-stream", "item": "choice-scarf",
                 "moves": ["rock-slide", "crunch", "earthquake", "ice-punch"],
                 "evs": {"hp": 0, "attack": 252, "defense": 4, "sp_attack": 0, "sp_defense": 0, "speed": 252},
                 "nature": "고집"},
            ],
        },
        {
            "source": "sample",
            "player_name": "Sample Ranker 2",
            "members": [
                {"pokemon_name": "greninja", "ability": "protean", "item": "mystic-water",
                 "moves": ["surf", "ice-beam", "dark-pulse", "extrasensory"],
                 "evs": {"hp": 0, "attack": 0, "defense": 4, "sp_attack": 252, "sp_defense": 0, "speed": 252},
                 "nature": "수줍음"},
                {"pokemon_name": "venusaur", "ability": "chlorophyll", "item": "miracle-seed",
                 "moves": ["giga-drain", "sludge-bomb", "sleep-powder", "leech-seed"],
                 "evs": {"hp": 252, "attack": 0, "defense": 0, "sp_attack": 252, "sp_defense": 4, "speed": 0},
                 "nature": "수줍음"},
            ],
        },
    ]


# ──────────────────────────────────────────────
# 진입점
# ──────────────────────────────────────────────

def main():
    args = sys.argv[1:]
    if not args or args[0] == "help":
        print(__doc__)
        return

    cmd = args[0]
    if cmd == "collect":
        cmd_collect()
    elif cmd == "rankers":
        cmd_rankers()
    elif cmd == "import":
        file_path = args[1] if len(args) > 1 else None
        cmd_import(file_path)
    elif cmd == "analyze":
        team_json = args[1] if len(args) > 1 else None
        n_sim = int(args[2]) if len(args) > 2 else 200
        cmd_analyze(team_json, n_sim)
    else:
        print(f"알 수 없는 명령어: {cmd}")
        print(__doc__)


if __name__ == "__main__":
    main()

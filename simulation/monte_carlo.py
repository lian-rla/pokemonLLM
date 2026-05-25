"""
몬테카를로 시뮬레이션: 사용자 파티 vs 랭커 파티들을 N회 반복 배틀하여 승률을 산출한다.
"""
import json
import copy
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor, as_completed
from tqdm import tqdm

from engine.models import Team, PokemonBuild, EVSpread
from engine.battle import SingleBattle

DATA_DIR = Path(__file__).parent.parent / "data"

DEFAULT_SIMULATIONS = 200  # 파티 쌍당 시뮬레이션 횟수


def _load_db(path: Path) -> dict[str, dict]:
    if not path.exists():
        return {}
    items = json.loads(path.read_text(encoding="utf-8"))
    return {item.get("name_en", item.get("name_ko", "")): item for item in items}


def load_databases() -> tuple[dict, dict]:
    pokemon_db_raw = json.loads(
        (DATA_DIR / "pokemon" / "pokemon_db.json").read_text(encoding="utf-8")
    ) if (DATA_DIR / "pokemon" / "pokemon_db.json").exists() else []

    pokemon_db: dict[str, dict] = {}
    for p in pokemon_db_raw:
        key_en = p.get("name_en", "").lower().replace(" ", "-")
        key_ko = p.get("name_ko", "")
        base = p.get("base_stats", {})
        entry = {
            "types": p.get("types", ["노말"]),
            "base_stats": {
                "hp": base.get("hp", 80),
                "attack": base.get("attack", 80),
                "defense": base.get("defense", 80),
                "sp_attack": base.get("sp_attack", 80),
                "sp_defense": base.get("sp_defense", 80),
                "speed": base.get("speed", 80),
            },
        }
        pokemon_db[key_en] = entry
        if key_ko:
            pokemon_db[key_ko] = entry

    move_db = _load_db(DATA_DIR / "moves" / "moves_db.json")
    # 키를 영문 소문자로 정규화
    move_db_normalized: dict[str, dict] = {}
    for k, v in move_db.items():
        normalized = k.lower().replace(" ", "-")
        move_db_normalized[normalized] = v
        ko = v.get("name_ko", "")
        if ko:
            move_db_normalized[ko] = v

    return pokemon_db, move_db_normalized


def _dict_to_team(team_dict: dict) -> Team:
    members = []
    for m in team_dict.get("members", []):
        evs_raw = m.get("evs", {})
        evs = EVSpread(
            hp=evs_raw.get("hp", 0),
            attack=evs_raw.get("attack", 0),
            defense=evs_raw.get("defense", 0),
            sp_attack=evs_raw.get("sp_attack", 0),
            sp_defense=evs_raw.get("sp_defense", 0),
            speed=evs_raw.get("speed", 0),
        )
        moves = [mv for mv in m.get("moves", []) if mv][:4]
        if not moves:
            moves = ["tackle"]  # 기본값
        members.append(PokemonBuild(
            pokemon_name=m.get("pokemon_name", ""),
            ability=m.get("ability", ""),
            item=m.get("item", ""),
            moves=moves,
            evs=evs,
            nature=m.get("nature", "무사"),
        ))
    return Team(members=members, source=team_dict.get("source", "ranker"))


def _run_one(user_team: Team, ranker_team: Team, pokemon_db: dict, move_db: dict) -> str:
    battle = SingleBattle(user_team, ranker_team, pokemon_db, move_db)
    return battle.run()


def simulate(
    user_team: Team,
    ranker_teams: list[dict],
    n_simulations: int = DEFAULT_SIMULATIONS,
    max_workers: int = 4,
    progress_callback=None,  # (current: int, total: int, ranker_name: str) -> None
) -> dict:
    if len(user_team.members) < 6:
        print(f"[경고] 사용자 파티가 {len(user_team.members)}마리입니다. "
              "6마리를 등록해야 3마리 선출이 가능합니다.")
    """
    사용자 파티를 랭커 파티들 전체와 시뮬레이션하고 결과를 반환한다.

    Returns:
        {
            "overall_win_rate": float,
            "total_battles": int,
            "wins": int,
            "losses": int,
            "draws": int,
            "per_team": [{"ranker_team": dict, "win_rate": float, "wins": int, ...}, ...]
        }
    """
    pokemon_db, move_db = load_databases()

    total_wins = total_losses = total_draws = 0
    per_team_results = []

    total_teams = len(ranker_teams)
    for team_idx, ranker_dict in enumerate(tqdm(ranker_teams, desc="랭커 파티 대결")):
        try:
            ranker_team = _dict_to_team(ranker_dict)
        except Exception as e:
            print(f"  [스킵] 랭커 팀 파싱 오류: {e}")
            continue

        wins = losses = draws = 0

        futures = []
        with ThreadPoolExecutor(max_workers=max_workers) as executor:
            for _ in range(n_simulations):
                futures.append(
                    executor.submit(_run_one, user_team, ranker_team, pokemon_db, move_db)
                )
            for f in as_completed(futures):
                result = f.result()
                if result == "A":
                    wins += 1
                elif result == "B":
                    losses += 1
                else:
                    draws += 1

        win_rate = wins / n_simulations if n_simulations > 0 else 0
        per_team_results.append({
            "ranker_team": ranker_dict,
            "win_rate": round(win_rate, 3),
            "wins": wins,
            "losses": losses,
            "draws": draws,
        })
        total_wins += wins
        total_losses += losses
        total_draws += draws

        if progress_callback:
            name = ranker_dict.get("player_name", "")
            progress_callback(team_idx + 1, total_teams, name)

    total = total_wins + total_losses + total_draws
    overall_win_rate = total_wins / total if total > 0 else 0

    return {
        "overall_win_rate": round(overall_win_rate, 3),
        "total_battles": total,
        "wins": total_wins,
        "losses": total_losses,
        "draws": total_draws,
        "per_team": per_team_results,
    }

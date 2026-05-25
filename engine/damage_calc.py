"""
Gen 9 데미지 계산식 구현.
공식: Damage = ((2*Lv/5 + 2) * Power * A/D) / 50 + 2) * Modifier
"""
import math
import random
from .models import calc_stat, NATURE_MODIFIERS, PokemonStats, EVSpread
from .type_chart import get_type_multiplier
from .name_resolver import normalize_item

LEVEL = 50


def _nature_multiplier(nature: str, stat_key: str) -> float:
    up, down = NATURE_MODIFIERS.get(nature, ("none", "none"))
    if up == stat_key:
        return 1.1
    if down == stat_key:
        return 0.9
    return 1.0


def get_effective_stats(base: PokemonStats, evs: EVSpread, nature: str) -> dict[str, int]:
    """노력치와 성격을 적용한 실수치를 반환한다."""
    return {
        "hp":         calc_stat(base.hp, evs.hp, LEVEL, is_hp=True),
        "attack":     calc_stat(base.attack, evs.attack, LEVEL,
                                nature_mod=_nature_multiplier(nature, "attack")),
        "defense":    calc_stat(base.defense, evs.defense, LEVEL,
                                nature_mod=_nature_multiplier(nature, "defense")),
        "sp_attack":  calc_stat(base.sp_attack, evs.sp_attack, LEVEL,
                                nature_mod=_nature_multiplier(nature, "sp_attack")),
        "sp_defense": calc_stat(base.sp_defense, evs.sp_defense, LEVEL,
                                nature_mod=_nature_multiplier(nature, "sp_defense")),
        "speed":      calc_stat(base.speed, evs.speed, LEVEL,
                                nature_mod=_nature_multiplier(nature, "speed")),
    }


def calc_damage(
    attacker_stats: dict[str, int],
    defender_stats: dict[str, int],
    move_power: int,
    move_type: str,
    move_category: str,          # "물리" | "특수"
    attacker_types: list[str],
    defender_types: list[str],
    attacker_item: str = "",
    defender_item: str = "",
    is_critical: bool = False,
    random_roll: bool = True,
) -> int:
    """단일 기술의 데미지를 계산한다."""
    if move_power <= 0:
        return 0

    # 공격/방어 스탯 선택
    if move_category == "물리":
        a = attacker_stats["attack"]
        d = defender_stats["defense"]
    else:
        a = attacker_stats["sp_attack"]
        d = defender_stats["sp_defense"]

    # 급소 (방어 무시 + 1.5배)
    if is_critical:
        d = int(d * 0.75)
        crit_mod = 1.5
    else:
        crit_mod = 1.0

    # 기본 데미지
    base = math.floor((math.floor(2 * LEVEL / 5 + 2) * move_power * a / d) / 50 + 2)

    # 타입 일치 보정 (STAB)
    stab = 1.5 if move_type in attacker_types else 1.0

    # 타입 상성
    type_mult = get_type_multiplier(move_type, defender_types)

    # 지닌물건 효과 (공격 측)
    item_atk_mod = _item_attack_modifier(attacker_item, move_type)

    # 지닌물건 효과 (방어 측 - 약점 경감 열매)
    item_def_mod = _item_defense_modifier(defender_item, move_type, type_mult)

    # 랜덤 요소 (85~100%)
    rand = (random.randint(85, 100) / 100) if random_roll else 1.0

    damage = math.floor(base * stab * type_mult * crit_mod * item_atk_mod * item_def_mod * rand)
    return max(1, damage) if type_mult > 0 else 0


# 타입명 → 타입 강화 도구 영문 이름 매핑
_TYPE_BOOST_ITEMS: dict[str, str] = {
    "불꽃": "charcoal", "물": "mystic-water", "풀": "miracle-seed",
    "전기": "magnet", "비행": "sharp-beak", "독": "poison-barb",
    "땅": "soft-sand", "바위": "hard-stone", "벌레": "silver-powder",
    "격투": "black-belt", "고스트": "spell-tag", "에스퍼": "twisted-spoon",
    "얼음": "never-melt-ice", "드래곤": "dragon-fang", "악": "black-glasses",
    "강철": "metal-coat", "페어리": "fairy-feather", "노말": "",
}

_TYPE_DEFENSE_BERRIES: dict[str, str] = {
    "얼음": "yache-berry", "물": "passho-berry", "드래곤": "haban-berry",
    "격투": "chople-berry", "풀": "rindo-berry", "불꽃": "occa-berry",
    "악": "colbur-berry", "고스트": "kasib-berry", "바위": "charti-berry",
    "땅": "shuca-berry", "전기": "wacan-berry", "에스퍼": "payapa-berry",
    "벌레": "tanga-berry", "노말": "chilan-berry", "강철": "babiri-berry",
    "페어리": "roseli-berry", "비행": "coba-berry", "독": "nanum-berry",
}


def _item_attack_modifier(item: str, move_type: str) -> float:
    item_key = normalize_item(item)
    expected = _TYPE_BOOST_ITEMS.get(move_type, "")
    if expected and item_key == expected:
        return 1.2
    return 1.0


def _item_defense_modifier(item: str, move_type: str, type_mult: float) -> float:
    """약점 공격 시 방어 열매로 50% 경감."""
    item_key = normalize_item(item)
    expected = _TYPE_DEFENSE_BERRIES.get(move_type, "")
    if expected and item_key == expected and type_mult >= 2.0:
        return 0.5
    return 1.0

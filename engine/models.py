from __future__ import annotations
from enum import Enum
from typing import Optional
from pydantic import BaseModel, Field


class PokemonType(str, Enum):
    NORMAL = "노말"
    FIRE = "불꽃"
    WATER = "물"
    ELECTRIC = "전기"
    GRASS = "풀"
    ICE = "얼음"
    FIGHTING = "격투"
    POISON = "독"
    GROUND = "땅"
    FLYING = "비행"
    PSYCHIC = "에스퍼"
    BUG = "벌레"
    ROCK = "바위"
    GHOST = "고스트"
    DRAGON = "드래곤"
    DARK = "악"
    STEEL = "강철"
    FAIRY = "페어리"


class StatusCondition(str, Enum):
    NONE = "none"
    BURN = "burn"        # 화상
    FREEZE = "freeze"    # 얼음
    PARALYSIS = "paralysis"  # 마비
    POISON = "poison"    # 독
    TOXIC = "toxic"      # 맹독
    SLEEP = "sleep"      # 잠듦


class MoveCategory(str, Enum):
    PHYSICAL = "물리"
    SPECIAL = "특수"
    STATUS = "변화"


class MoveData(BaseModel):
    name: str
    name_en: str
    type: PokemonType
    category: MoveCategory
    power: Optional[int] = None
    accuracy: Optional[int] = None
    pp: int
    priority: int = 0
    effect: Optional[str] = None


class ItemData(BaseModel):
    name: str
    name_en: str
    effect: str
    category: str  # defense, power_boost, recovery, stat_boost, mega_stone


class AbilityData(BaseModel):
    name: str
    name_en: str
    effect: str


class PokemonStats(BaseModel):
    hp: int
    attack: int
    defense: int
    sp_attack: int
    sp_defense: int
    speed: int


class PokemonData(BaseModel):
    """포켓몬 챔피언스 사용 가능 포켓몬 기본 데이터"""
    id: int
    name: str
    name_en: str
    types: list[PokemonType]
    base_stats: PokemonStats
    abilities: list[str]
    learnable_moves: list[str] = Field(default_factory=list)
    mega_evolution: Optional[str] = None


class EVSpread(BaseModel):
    hp: int = 0
    attack: int = 0
    defense: int = 0
    sp_attack: int = 0
    sp_defense: int = 0
    speed: int = 0

    def total(self) -> int:
        return self.hp + self.attack + self.defense + self.sp_attack + self.sp_defense + self.speed


class PokemonBuild(BaseModel):
    """사용자 또는 랭커가 구성한 개별 포켓몬 빌드"""
    pokemon_name: str
    ability: str
    item: str
    moves: list[str] = Field(min_length=1, max_length=4)
    evs: EVSpread = Field(default_factory=EVSpread)
    nature: str = "무사"

    def model_post_init(self, __context) -> None:
        # 포켓몬 챔피언스는 본편과 EV 총합 규칙이 다를 수 있어 스탯별 상한(252)만 검사
        for field, val in self.evs.model_dump().items():
            if val > 252:
                raise ValueError(f"노력치 {field}={val}이 252를 초과합니다.")


class Team(BaseModel):
    """6마리로 구성된 파티"""
    members: list[PokemonBuild] = Field(min_length=1, max_length=6)
    source: str = "user"  # "user" | "ranker"
    player_name: Optional[str] = None
    rating: Optional[int] = None


# 성격 보정 테이블 (올리는 능력치, 내리는 능력치)
NATURE_MODIFIERS: dict[str, tuple[str, str]] = {
    "무사": ("none", "none"),
    "용감": ("attack", "speed"),
    "외로운": ("attack", "defense"),
    "개구쟁이": ("attack", "sp_defense"),
    "거친": ("attack", "sp_attack"),
    "성실": ("defense", "attack"),
    "장난꾸러기": ("defense", "sp_attack"),
    "느긋": ("defense", "speed"),
    "온순": ("defense", "sp_defense"),
    "수줍음": ("sp_attack", "attack"),
    "조심스러운": ("sp_attack", "defense"),
    "차분": ("sp_attack", "speed"),
    "얌전": ("sp_attack", "sp_defense"),
    "명랑": ("speed", "attack"),
    "성급": ("speed", "defense"),
    "소심": ("speed", "sp_attack"),
    "겁쟁이": ("speed", "sp_defense"),
    "신중": ("sp_defense", "attack"),
    "촐랑": ("sp_defense", "defense"),
    "변덕": ("sp_defense", "sp_attack"),
    "냉정": ("sp_defense", "speed"),
    "고집": ("attack", "sp_attack"),  # Adamant
    "얼뜨기": ("none", "none"),
    "개구": ("none", "none"),
    "덜렁": ("none", "none"),
}


def calc_stat(base: int, ev: int, level: int = 50, is_hp: bool = False, nature_mod: float = 1.0) -> int:
    """Gen 9 스탯 계산식 (개체값 31 고정, 레벨 50)"""
    iv = 31
    if is_hp:
        return ((base * 2 + iv + ev // 4) * level // 100) + level + 10
    raw = ((base * 2 + iv + ev // 4) * level // 100) + 5
    return int(raw * nature_mod)

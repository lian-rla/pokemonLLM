"""
메가진화 데이터: 메가스톤 → (기본 포켓몬, 메가 폼) 매핑
"""

# stone_en → {base: 기본 포켓몬 en, mega_form: 메가 폼 en, name_ko: 한국어 스톤 이름}
MEGA_STONE_MAP: dict[str, dict] = {
    "venusaurite":    {"base": "venusaur",   "mega_form": "venusaur-mega",    "name_ko": "이상해꽃나이트"},
    "charizardite-x": {"base": "charizard",  "mega_form": "charizard-mega-x", "name_ko": "리자몽나이트X"},
    "charizardite-y": {"base": "charizard",  "mega_form": "charizard-mega-y", "name_ko": "리자몽나이트Y"},
    "blastoisinite":  {"base": "blastoise",  "mega_form": "blastoise-mega",   "name_ko": "거북왕나이트"},
    "alakazite":      {"base": "alakazam",   "mega_form": "alakazam-mega",    "name_ko": "후딘나이트"},
    "gengarite":      {"base": "gengar",     "mega_form": "gengar-mega",      "name_ko": "팬텀나이트"},
    "kangaskhanite":  {"base": "kangaskhan", "mega_form": "kangaskhan-mega",  "name_ko": "캥카나이트"},
    "pinsirite":      {"base": "pinsir",     "mega_form": "pinsir-mega",      "name_ko": "쁘사이저나이트"},
    "gyaradosite":    {"base": "gyarados",   "mega_form": "gyarados-mega",    "name_ko": "갸라도스나이트"},
    "aerodactylite":  {"base": "aerodactyl", "mega_form": "aerodactyl-mega",  "name_ko": "프테라나이트"},
    "ampharosite":    {"base": "ampharos",   "mega_form": "ampharos-mega",    "name_ko": "전룡나이트"},
    "scizorite":      {"base": "scizor",     "mega_form": "scizor-mega",      "name_ko": "핫삼나이트"},
    "heracronite":    {"base": "heracross",  "mega_form": "heracross-mega",   "name_ko": "헤라크로스나이트"},
    "houndoominite":  {"base": "houndoom",   "mega_form": "houndoom-mega",    "name_ko": "헬가나이트"},
    "tyranitarite":   {"base": "tyranitar",  "mega_form": "tyranitar-mega",   "name_ko": "마기라스나이트"},
    "blazikenite":    {"base": "blaziken",   "mega_form": "blaziken-mega",    "name_ko": "번치코나이트"},
    "gardevoirite":   {"base": "gardevoir",  "mega_form": "gardevoir-mega",   "name_ko": "가디안나이트"},
    "mawilite":       {"base": "mawile",     "mega_form": "mawile-mega",      "name_ko": "입치트나이트"},
    "aggronite":      {"base": "aggron",     "mega_form": "aggron-mega",      "name_ko": "보스로라나이트"},
    "medichamite":    {"base": "medicham",   "mega_form": "medicham-mega",    "name_ko": "메디폼나이트"},
    "manectite":      {"base": "manectric",  "mega_form": "manectric-mega",   "name_ko": "라이볼트나이트"},
    "banettite":      {"base": "banette",    "mega_form": "banette-mega",     "name_ko": "다꼬리나이트"},
    "absolite":       {"base": "absol",      "mega_form": "absol-mega",       "name_ko": "앱솔나이트"},
    "salamencite":    {"base": "salamence",  "mega_form": "salamence-mega",   "name_ko": "보만다나이트"},
    "metagrossite":   {"base": "metagross",  "mega_form": "metagross-mega",   "name_ko": "메타그로스나이트"},
    "latiasite":      {"base": "latias",     "mega_form": "latias-mega",      "name_ko": "라티아스나이트"},
    "latiosite":      {"base": "latios",     "mega_form": "latios-mega",      "name_ko": "라티오스나이트"},
    "garchompite":    {"base": "garchomp",   "mega_form": "garchomp-mega",    "name_ko": "한카리아스나이트"},
    "lucarionite":    {"base": "lucario",    "mega_form": "lucario-mega",     "name_ko": "루카리오나이트"},
    "abomasite":      {"base": "abomasnow",  "mega_form": "abomasnow-mega",   "name_ko": "눈설왕나이트"},
    "beedrillite":    {"base": "beedrill",   "mega_form": "beedrill-mega",    "name_ko": "독침붕나이트"},
    "pidgeotite":     {"base": "pidgeot",    "mega_form": "pidgeot-mega",     "name_ko": "피죤투나이트"},
    "slowbronite":    {"base": "slowbro",    "mega_form": "slowbro-mega",     "name_ko": "야도란나이트"},
    "steelixite":     {"base": "steelix",    "mega_form": "steelix-mega",     "name_ko": "강철톤나이트"},
    "sceptilite":     {"base": "sceptile",   "mega_form": "sceptile-mega",    "name_ko": "나무킹나이트"},
    "swampertite":    {"base": "swampert",   "mega_form": "swampert-mega",    "name_ko": "대짱이나이트"},
    "sablenite":      {"base": "sableye",    "mega_form": "sableye-mega",     "name_ko": "씰리언나이트"},
    "sharpedonite":   {"base": "sharpedo",   "mega_form": "sharpedo-mega",    "name_ko": "샤크나이트"},
    "cameruptite":    {"base": "camerupt",   "mega_form": "camerupt-mega",    "name_ko": "폭발두더지나이트"},
    "altarianite":    {"base": "altaria",    "mega_form": "altaria-mega",     "name_ko": "파비코나이트"},
    "glalitite":      {"base": "glalie",     "mega_form": "glalie-mega",      "name_ko": "얼음귀신나이트"},
    "lopunnite":      {"base": "lopunny",    "mega_form": "lopunny-mega",     "name_ko": "로파파나이트"},
    "galladite":      {"base": "gallade",    "mega_form": "gallade-mega",     "name_ko": "엘레이드나이트"},
    "audinite":       {"base": "audino",     "mega_form": "audino-mega",      "name_ko": "나시나이트"},
    "diancite":       {"base": "diancie",    "mega_form": "diancie-mega",     "name_ko": "디안시나이트"},
    # 챔피언스 전용 메가진화 (게임 내 확인된 것만 추가)
    "froslasite":     {"base": "froslass",   "mega_form": "froslass-mega",    "name_ko": "눈여아나이트"},
}


def get_mega_form(stone_en: str, base_pokemon_en: str) -> str | None:
    """메가스톤과 기본 포켓몬이 일치하면 메가 폼 영문명 반환, 아니면 None."""
    entry = MEGA_STONE_MAP.get(stone_en)
    if entry and entry["base"] == base_pokemon_en:
        return entry["mega_form"]
    return None

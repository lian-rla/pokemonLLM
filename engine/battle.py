"""
포켓몬 챔피언스 싱글배틀 시뮬레이션 엔진.
턴제 배틀을 규칙 기반으로 진행하며 승/패를 반환한다.
"""
from __future__ import annotations
import random
import copy
from dataclasses import dataclass, field

from .models import PokemonBuild, Team, StatusCondition, NATURE_MODIFIERS
from .damage_calc import get_effective_stats, calc_damage
from .type_chart import get_type_multiplier, get_weaknesses
from .name_resolver import normalize_pokemon, normalize_move, normalize_item


MAX_TURNS = 200  # 무한 루프 방지


@dataclass
class BattlePokemon:
    """배틀 중 상태를 추적하는 포켓몬 객체."""
    build: PokemonBuild
    base_stats: dict        # {hp, attack, defense, sp_attack, sp_defense, speed}
    types: list[str]
    max_hp: int
    current_hp: int
    status: StatusCondition = StatusCondition.NONE
    toxic_counter: int = 0
    sleep_turns: int = 0
    has_mega_evolved: bool = False

    # 랭크 변화 (+6 ~ -6)
    rank: dict[str, int] = field(default_factory=lambda: {
        "attack": 0, "defense": 0, "sp_attack": 0,
        "sp_defense": 0, "speed": 0, "accuracy": 0, "evasion": 0,
    })

    # 소모성 아이템 사용 여부
    item_used: bool = False

    # ── 상대방에게 공개된 정보 ──────────────────────
    # 이 포켓몬이 사용해서 상대방이 목격한 기술 목록
    revealed_moves: set = field(default_factory=set)
    # 아이템/특성이 발동되어 상대방에게 공개됐는지
    item_revealed: bool = False
    ability_revealed: bool = False

    @property
    def is_fainted(self) -> bool:
        return self.current_hp <= 0

    def effective_stat(self, stat: str) -> int:
        base = self.base_stats[stat]
        rank_val = self.rank.get(stat, 0)
        if rank_val >= 0:
            mult = (2 + rank_val) / 2
        else:
            mult = 2 / (2 - rank_val)
        result = int(base * mult)
        # 화상: 물리 공격력 절반
        if self.status == StatusCondition.BURN and stat == "attack":
            result = result // 2
        return max(1, result)

    def apply_end_of_turn(self) -> None:
        """턴 종료 처리: 독/맹독 피해, 먹다남은음식 회복."""
        if self.is_fainted:
            return

        # 먹다남은음식 (첫 발동 시 공개)
        if normalize_item(self.build.item) == "leftovers" and not self.item_used:
            heal = max(1, self.max_hp // 16)
            self.current_hp = min(self.max_hp, self.current_hp + heal)
            self.item_revealed = True

        # 화상 피해
        if self.status == StatusCondition.BURN:
            dmg = max(1, self.max_hp // 16)
            self.current_hp = max(0, self.current_hp - dmg)

        # 독 피해
        if self.status == StatusCondition.POISON:
            dmg = max(1, self.max_hp // 8)
            self.current_hp = max(0, self.current_hp - dmg)

        # 맹독 피해 (매 턴 증가)
        if self.status == StatusCondition.TOXIC:
            self.toxic_counter += 1
            dmg = max(1, self.max_hp * self.toxic_counter // 16)
            self.current_hp = max(0, self.current_hp - dmg)

    def apply_sitrus_berry(self) -> None:
        if (not self.item_used and
                normalize_item(self.build.item) == "sitrus-berry" and
                self.current_hp <= self.max_hp // 2):
            heal = self.max_hp // 4
            self.current_hp = min(self.max_hp, self.current_hp + heal)
            self.item_used = True
            self.item_revealed = True   # 발동 → 상대에게 공개

    def apply_lum_berry(self) -> None:
        if (not self.item_used and
                normalize_item(self.build.item) == "lum-berry" and
                self.status != StatusCondition.NONE):
            self.status = StatusCondition.NONE
            self.toxic_counter = 0
            self.item_used = True
            self.item_revealed = True   # 발동 → 상대에게 공개

    def apply_end_of_turn_item_reveal(self) -> None:
        """먹다남은음식처럼 매 턴 발동하는 아이템은 첫 회복 시 공개."""
        if normalize_item(self.build.item) == "leftovers" and not self.item_revealed:
            self.item_revealed = True


TEAM_SELECT_SIZE = 3  # 6마리 중 선출 인원


class TeamSelector:
    """
    팀 프리뷰 단계에서 6마리 중 3마리를 고른다.
    상대 파티의 타입 구성을 보고 가장 유리한 3마리를 선택한다.
    """

    def select(
        self,
        my_party: list[BattlePokemon],
        opp_party: list[BattlePokemon],
        move_db: dict[str, dict],
    ) -> list[BattlePokemon]:
        """my_party(6마리)에서 최적 3마리를 골라 반환한다."""
        if len(my_party) <= TEAM_SELECT_SIZE:
            return list(my_party)

        scores = [self._score(p, opp_party, move_db) for p in my_party]
        ranked = sorted(range(len(my_party)), key=lambda i: -scores[i])
        return [my_party[i] for i in ranked[:TEAM_SELECT_SIZE]]

    def _score(
        self,
        poke: BattlePokemon,
        opp_party: list[BattlePokemon],
        move_db: dict[str, dict],
    ) -> float:
        """
        팀 프리뷰 기준 선출 점수.
        팀 프리뷰에서 알 수 있는 정보:
          - 상대 포켓몬의 타입 (공개 정보)
          - 내 포켓몬의 기술/타입 (내가 알고 있음)
        알 수 없는 정보:
          - 상대의 기술 배치, 도구, 특성 (사용 전까지 비공개)
        """
        score = 0.0
        my_weaknesses = get_weaknesses(poke.types)

        for opp in opp_party:
            # 내 기술 vs 상대 타입 (내 기술은 내가 알고 있음)
            for move_name in poke.build.moves:
                move = move_db.get(normalize_move(move_name))
                if not move or move.get("category") == "변화":
                    continue
                power = move.get("power") or 0
                move_type = move.get("type", "노말")
                type_mult = get_type_multiplier(move_type, opp.types)
                stab = 1.5 if move_type in poke.types else 1.0
                score += power * type_mult * stab * 0.01

            # 상대 타입 기준 내 타입 약점 패널티
            # (상대가 어떤 기술을 쓸지 모르지만, 상대 타입 기술을 쓸 가능성을 가정)
            for opp_type in opp.types:
                my_mult = my_weaknesses.get(opp_type, 1.0)
                if my_mult >= 2.0:
                    score -= 8 * my_mult

            # 속도 우위 보너스
            if poke.effective_stat("speed") > opp.effective_stat("speed"):
                score += 5

        return score


class BattleAI:
    """규칙 기반 AI: 기술 선택 + 교체 판단."""

    # 교체 결정 임계값: 벤치 포켓몬의 유리함이 이 값 이상일 때만 교체
    SWITCH_THRESHOLD = 4

    def choose_action(
        self,
        my_active: BattlePokemon,
        opp_active: BattlePokemon,
        bench: list[tuple[int, BattlePokemon]],  # (party_idx, pokemon)
        move_db: dict[str, dict],
    ) -> tuple:
        """
        행동을 결정한다.
        Returns:
            ("move", move_name)  — 기술 사용
            ("switch", party_idx) — 교체
        """
        switch_target = self._decide_switch(my_active, opp_active, bench, move_db)
        if switch_target is not None:
            return ("switch", switch_target)

        move_name = self._best_move(my_active, opp_active, move_db)
        return ("move", move_name or my_active.build.moves[0])

    def _best_move(
        self,
        attacker: BattlePokemon,
        defender: BattlePokemon,
        move_db: dict[str, dict],
    ) -> str | None:
        best_move, best_score = None, -1
        for move_name in attacker.build.moves:
            move = move_db.get(normalize_move(move_name))
            if not move:
                continue
            if move["category"] == "변화":
                score = 30
            else:
                power = move.get("power") or 0
                move_type = move.get("type", "노말")
                type_mult = get_type_multiplier(move_type, defender.types)
                stab = 1.5 if move_type in attacker.types else 1.0
                score = power * type_mult * stab
            if score > best_score:
                best_score, best_move = score, move_name
        return best_move

    def _decide_switch(
        self,
        my_active: BattlePokemon,
        opp_active: BattlePokemon,
        bench: list[tuple[int, BattlePokemon]],
        move_db: dict[str, dict],
    ) -> int | None:
        """교체할 파티 인덱스를 반환. 교체하지 않으면 None.
        상대의 공개된 기술/타입 정보만 사용한다."""
        if not bench:
            return None

        # 상대가 공개한 기술 기반으로 위협 점수 계산
        my_weakness = _threat_score(my_active, opp_active, move_db, revealed_only=True)
        if my_weakness < 2:
            return None

        best_idx, best_gain = None, 0
        for party_idx, bench_poke in bench:
            gain = _matchup_score(bench_poke, opp_active, move_db, revealed_only=True) - my_weakness
            if gain > best_gain:
                best_gain, best_idx = gain, party_idx

        return best_idx if best_gain >= self.SWITCH_THRESHOLD else None

    def best_forced_switch(
        self,
        bench: list[tuple[int, BattlePokemon]],
        opp_active: BattlePokemon,
        move_db: dict[str, dict],
    ) -> int:
        """기절 후 강제 교체. 상대의 공개된 정보만 사용한다."""
        if not bench:
            raise ValueError("교체 가능한 포켓몬이 없습니다.")
        best_idx = bench[0][0]
        best_score = -999
        for party_idx, poke in bench:
            score = _matchup_score(poke, opp_active, move_db, revealed_only=True)
            if score > best_score:
                best_score, best_idx = score, party_idx
        return best_idx


def _threat_score(
    target: BattlePokemon,
    attacker: BattlePokemon,
    move_db: dict[str, dict],
    revealed_only: bool = False,
) -> float:
    """
    attacker가 target에게 얼마나 위협적인지 점수를 반환한다.
    revealed_only=True 이면 상대에게 공개된(사용한) 기술만 사용한다.
    """
    score = 0.0
    target_wk = get_weaknesses(target.types)

    # 평가할 기술 목록 결정
    if revealed_only:
        # 상대가 실제로 쓴 기술만 알 수 있음
        move_names = list(attacker.revealed_moves)
        # 기술을 아직 하나도 쓰지 않았으면 타입 기반 최소 위협만 계산
        if not move_names:
            for atk_type in attacker.types:
                mult = target_wk.get(atk_type, 1.0)
                score += 60 * mult * 0.01  # 기본 위력 60 가정
            return score
    else:
        move_names = attacker.build.moves

    for move_name in move_names:
        move = move_db.get(normalize_move(move_name))
        if not move or move.get("category") == "변화":
            continue
        move_type = move.get("type", "노말")
        mult = target_wk.get(move_type, 1.0)
        power = move.get("power") or 0
        stab = 1.5 if move_type in attacker.types else 1.0
        score += power * mult * stab * 0.01
    return score


def _matchup_score(
    my_poke: BattlePokemon,
    opp_active: BattlePokemon,
    move_db: dict[str, dict],
    revealed_only: bool = False,
) -> float:
    """my_poke vs opp_active 매치업 유리함 점수 (높을수록 유리)."""
    # 내가 상대를 얼마나 위협: 내 기술은 내가 알고 있음
    atk = _threat_score(opp_active, my_poke, move_db, revealed_only=False)
    # 상대가 나를 얼마나 위협: 상대 기술은 공개된 것만 앎
    defense = _threat_score(my_poke, opp_active, move_db, revealed_only=revealed_only)
    spd_bonus = 3.0 if my_poke.effective_stat("speed") > opp_active.effective_stat("speed") else 0.0
    return atk - defense + spd_bonus


class SingleBattle:
    """
    싱글배틀 1회 시뮬레이션.
    - 6마리 등록 후 상대 6마리를 보고 3마리 선출 (동시, 독립)
    - 배틀 시작 시 리드 포켓몬만 공개
    - 교체/기절 시 새 포켓몬이 상대에게 공개됨
    """

    def __init__(
        self,
        team_a: Team,
        team_b: Team,
        pokemon_db: dict[str, dict],
        move_db: dict[str, dict],
    ):
        self.pokemon_db = pokemon_db
        self.move_db = move_db
        self.ai = BattleAI()
        self.selector = TeamSelector()
        self.mega_used_a = False  # A측 메가진화 사용 여부
        self.mega_used_b = False  # B측 메가진화 사용 여부

        full_party_a = [self._make_battle_pokemon(b) for b in team_a.members]
        full_party_b = [self._make_battle_pokemon(b) for b in team_b.members]

        # 팀 프리뷰: 상대 6마리를 보고 독립적으로 3마리 선출
        self.party_a = self.selector.select(full_party_a, full_party_b, move_db)
        self.party_b = self.selector.select(full_party_b, full_party_a, move_db)

        self.active_a = 0
        self.active_b = 0

        # 정보 공개 상태: 리드(인덱스 0)만 서로에게 공개된 상태로 시작
        # revealed_to_a = B의 파티 중 A가 목격한 인덱스 집합
        self.revealed_to_a: set[int] = {0}
        self.revealed_to_b: set[int] = {0}

    # ── 헬퍼 ──────────────────────────────────────

    def _make_battle_pokemon(self, build: PokemonBuild) -> BattlePokemon:
        poke_data = self.pokemon_db.get(normalize_pokemon(build.pokemon_name), {})
        base = poke_data.get("base_stats", {
            "hp": 80, "attack": 80, "defense": 80,
            "sp_attack": 80, "sp_defense": 80, "speed": 80,
        })
        from .models import PokemonStats
        stats = get_effective_stats(PokemonStats(**base), build.evs, build.nature)
        return BattlePokemon(
            build=build,
            base_stats=stats,
            types=poke_data.get("types", ["노말"]),
            max_hp=stats["hp"],
            current_hp=stats["hp"],
        )

    def _bench(self, party: list[BattlePokemon], active: int) -> list[tuple[int, BattlePokemon]]:
        """교체 가능한 (인덱스, 포켓몬) 목록."""
        return [(i, p) for i, p in enumerate(party) if i != active and not p.is_fainted]

    def _do_switch(self, side: str, new_party_idx: int) -> None:
        """교체 실행 + 상대방에게 새 포켓몬 공개."""
        if side == "a":
            self.active_a = new_party_idx
            self.revealed_to_b.add(new_party_idx)   # B가 A의 새 포켓몬을 봄
        else:
            self.active_b = new_party_idx
            self.revealed_to_a.add(new_party_idx)   # A가 B의 새 포켓몬을 봄

    def _forced_switch(self, side: str) -> bool:
        """
        기절 후 강제 교체. 남은 포켓몬이 없으면 False 반환.
        상대의 현재 활성 포켓몬 정보를 사용해 최선의 교체 상대를 선택한다.
        """
        if side == "a":
            bench = self._bench(self.party_a, self.active_a)
            if not bench:
                return False
            opp_active = self.party_b[self.active_b]
            new_idx = self.ai.best_forced_switch(bench, opp_active, self.move_db)
            self._do_switch("a", new_idx)
        else:
            bench = self._bench(self.party_b, self.active_b)
            if not bench:
                return False
            opp_active = self.party_a[self.active_a]
            new_idx = self.ai.best_forced_switch(bench, opp_active, self.move_db)
            self._do_switch("b", new_idx)
        return True

    # ── 메가진화 ────────────────────────────────────

    def _try_mega_evolve(self, pokemon: BattlePokemon, side: str) -> None:
        """기술 사용 직전 메가진화 조건 확인 후 발동. 배틀당 진영별 1회."""
        if side == "a" and self.mega_used_a:
            return
        if side == "b" and self.mega_used_b:
            return
        if pokemon.has_mega_evolved:
            return

        from .mega import get_mega_form
        stone_en = normalize_item(pokemon.build.item)
        base_en = normalize_pokemon(pokemon.build.pokemon_name)
        mega_form = get_mega_form(stone_en, base_en)
        if not mega_form:
            return

        mega_data = self.pokemon_db.get(mega_form, {})
        if not mega_data or not mega_data.get("base_stats"):
            return

        from .models import PokemonStats
        mega_stats = get_effective_stats(
            PokemonStats(**mega_data["base_stats"]),
            pokemon.build.evs,
            pokemon.build.nature,
        )
        # HP는 현재 비율 유지
        hp_ratio = pokemon.current_hp / max(1, pokemon.max_hp)
        pokemon.max_hp = mega_stats["hp"]
        pokemon.current_hp = max(1, int(pokemon.max_hp * hp_ratio))
        pokemon.base_stats = mega_stats

        # 타입 변경
        mega_types = mega_data.get("types")
        if mega_types:
            pokemon.types = list(mega_types)

        pokemon.has_mega_evolved = True
        if side == "a":
            self.mega_used_a = True
        else:
            self.mega_used_b = True

    # ── 기술 실행 ──────────────────────────────────

    def _execute_move(self, attacker: BattlePokemon, defender: BattlePokemon, move_name: str, attacker_side: str = "") -> None:
        # 기술 사용 직전 메가진화 발동 확인
        if attacker_side:
            self._try_mega_evolve(attacker, attacker_side)

        move = self.move_db.get(normalize_move(move_name))
        if not move:
            return

        # 기술 사용 → 상대방에게 공개
        attacker.revealed_moves.add(normalize_move(move_name))

        category = move.get("category", "변화")
        if category == "변화":
            self._apply_status_move(attacker, defender, move)
            return

        power = move.get("power") or 0
        accuracy = move.get("accuracy") or 100

        if random.randint(1, 100) > accuracy:
            return

        is_crit = random.randint(1, 24) == 1
        dmg = calc_damage(
            attacker_stats=attacker.base_stats,
            defender_stats=defender.base_stats,
            move_power=power,
            move_type=move["type"],
            move_category=category,
            attacker_types=attacker.types,
            defender_types=defender.types,
            attacker_item=attacker.build.item,
            defender_item=defender.build.item,
            is_critical=is_crit,
        )

        if not defender.item_used:
            from .damage_calc import _TYPE_DEFENSE_BERRIES
            expected_berry = _TYPE_DEFENSE_BERRIES.get(move["type"], "")
            if expected_berry and normalize_item(defender.build.item) == expected_berry:
                if get_type_multiplier(move["type"], defender.types) >= 2.0:
                    dmg = dmg // 2
                    defender.item_used = True
                    defender.item_revealed = True   # 발동 → 공개

        defender.current_hp = max(0, defender.current_hp - dmg)
        defender.apply_sitrus_berry()
        defender.apply_lum_berry()

    def _apply_status_move(self, attacker: BattlePokemon, defender: BattlePokemon, move: dict) -> None:
        effect = move.get("effect", "").lower()
        if "paralyze" in effect or "paralysis" in effect:
            if defender.status == StatusCondition.NONE:
                defender.status = StatusCondition.PARALYSIS
        elif "poison" in effect:
            if defender.status == StatusCondition.NONE:
                defender.status = StatusCondition.POISON

    def _determine_order(self, poke_a: BattlePokemon, poke_b: BattlePokemon,
                         move_a: str, move_b: str) -> bool:
        """True면 A가 먼저."""
        ma = self.move_db.get(normalize_move(move_a), {})
        mb = self.move_db.get(normalize_move(move_b), {})
        pri_a, pri_b = ma.get("priority", 0), mb.get("priority", 0)
        if pri_a != pri_b:
            return pri_a > pri_b

        spd_a = poke_a.effective_stat("speed")
        spd_b = poke_b.effective_stat("speed")
        quick_a = normalize_item(poke_a.build.item) == "quick-claw" and random.random() < 0.2
        quick_b = normalize_item(poke_b.build.item) == "quick-claw" and random.random() < 0.2
        if normalize_item(poke_a.build.item) == "choice-scarf":
            spd_a = int(spd_a * 1.5)
        if normalize_item(poke_b.build.item) == "choice-scarf":
            spd_b = int(spd_b * 1.5)
        if quick_a and not quick_b:
            return True
        if quick_b and not quick_a:
            return False
        if spd_a != spd_b:
            return spd_a > spd_b
        return random.random() < 0.5

    # ── 메인 루프 ──────────────────────────────────

    def run(self) -> str:
        """배틀을 진행하고 승자('A' | 'B' | 'draw')를 반환한다."""
        for _ in range(MAX_TURNS):
            poke_a = self.party_a[self.active_a]
            poke_b = self.party_b[self.active_b]

            bench_a = self._bench(self.party_a, self.active_a)
            bench_b = self._bench(self.party_b, self.active_b)

            # 양측 행동 결정 (동시, 서로의 결정을 모름)
            # 각자 상대의 현재 활성 포켓몬만 알 수 있음
            action_a = self.ai.choose_action(poke_a, poke_b, bench_a, self.move_db)
            action_b = self.ai.choose_action(poke_b, poke_a, bench_b, self.move_db)

            # Phase 1: 교체 처리 (기술보다 먼저)
            switched_a = action_a[0] == "switch"
            switched_b = action_b[0] == "switch"

            if switched_a:
                self._do_switch("a", action_a[1])
                poke_a = self.party_a[self.active_a]
            if switched_b:
                self._do_switch("b", action_b[1])
                poke_b = self.party_b[self.active_b]

            # Phase 2: 기술 처리
            # 교체한 쪽은 그 턴에 기술을 쓸 수 없음 (교체가 행동을 소모)
            if not switched_a and not switched_b:
                # 둘 다 기술: 속도/우선도로 순서 결정
                move_a, move_b = action_a[1], action_b[1]
                if self._determine_order(poke_a, poke_b, move_a, move_b):
                    if not poke_b.is_fainted:
                        self._execute_move(poke_a, poke_b, move_a, "a")
                    if not poke_a.is_fainted and not poke_b.is_fainted:
                        self._execute_move(poke_b, poke_a, move_b, "b")
                else:
                    if not poke_a.is_fainted:
                        self._execute_move(poke_b, poke_a, move_b, "b")
                    if not poke_b.is_fainted and not poke_a.is_fainted:
                        self._execute_move(poke_a, poke_b, move_a, "a")
            elif not switched_a:
                # B만 교체 → A의 기술이 교체 후 들어온 B를 공격
                self._execute_move(poke_a, poke_b, action_a[1], "a")
            elif not switched_b:
                # A만 교체 → B의 기술이 교체 후 들어온 A를 공격
                self._execute_move(poke_b, poke_a, action_b[1], "b")

            # Phase 3: 턴 종료 효과
            poke_a.apply_end_of_turn()
            poke_b.apply_end_of_turn()

            # Phase 4: 기절 처리 + 강제 교체
            if self.party_a[self.active_a].is_fainted:
                if not self._forced_switch("a"):
                    return "B"
            if self.party_b[self.active_b].is_fainted:
                if not self._forced_switch("b"):
                    return "A"

        return "draw"

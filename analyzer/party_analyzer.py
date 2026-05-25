"""
AI Agent: Gemini function calling 기반 파티 분석기.
LLM이 도구를 자율 호출하며 데이터를 수집하고 파티를 분석한다.

에이전트 루프:
  1) 파티 타입 커버리지 확인
  2) 취약 매치업 파악
  3) 교체 후보 조사 + 시뮬레이션 검증
  4) 한국어 최종 리포트 출력
"""
import copy
import json
import os
from pathlib import Path
from dotenv import load_dotenv
from google import genai
from google.genai import types

from engine.models import Team
from engine.type_chart import get_weaknesses
from engine.name_resolver import normalize_pokemon

load_dotenv()

DATA_DIR = Path(__file__).parent.parent / "data"
MODELS = ["gemini-2.0-flash-lite", "gemini-1.5-flash", "gemini-2.0-flash"]
MAX_AGENT_TURNS = 10  # 무한 루프 방지


# ── 공유 컨텍스트 ────────────────────────────────────────

class _AgentContext:
    """도구 함수들이 공유하는 배틀 데이터."""
    def __init__(
        self,
        user_team: Team,
        sim_result: dict,
        pokemon_db: dict,
        ranker_teams: list,
    ):
        self.user_team = user_team
        self.sim_result = sim_result
        self.pokemon_db = pokemon_db
        self.ranker_teams = ranker_teams


# ── 도구 함수 구현 ────────────────────────────────────────

def _tool_get_type_weaknesses(ctx: _AgentContext, pokemon_name: str) -> dict:
    """특정 포켓몬의 타입 약점·내성·무효를 반환한다."""
    key = normalize_pokemon(pokemon_name)
    poke_data = ctx.pokemon_db.get(key) or ctx.pokemon_db.get(pokemon_name, {})
    if not poke_data:
        return {"error": f"'{pokemon_name}'을 DB에서 찾을 수 없습니다."}
    poke_types = poke_data.get("types", [])
    wk = get_weaknesses(poke_types)
    return {
        "pokemon": pokemon_name,
        "types": poke_types,
        "weaknesses_x4": [t for t, m in wk.items() if m >= 4.0],
        "weaknesses_x2": [t for t, m in wk.items() if 2.0 <= m < 4.0],
        "resistances":   [t for t, m in wk.items() if 0 < m <= 0.5],
        "immunities":    [t for t, m in wk.items() if m == 0],
    }


def _tool_get_party_coverage(ctx: _AgentContext) -> dict:
    """파티 전체의 타입 약점·내성 마리 수를 집계한다."""
    weakness_count: dict[str, int] = {}
    resist_count: dict[str, int] = {}
    for member in ctx.user_team.members:
        poke_data = ctx.pokemon_db.get(normalize_pokemon(member.pokemon_name), {})
        poke_types = poke_data.get("types", ["노말"])
        wk = get_weaknesses(poke_types)
        for t, m in wk.items():
            if m >= 2.0:
                weakness_count[t] = weakness_count.get(t, 0) + 1
            elif 0 < m < 1.0:
                resist_count[t] = resist_count.get(t, 0) + 1
    return {
        "party_size": len(ctx.user_team.members),
        "weaknesses_by_count": dict(sorted(weakness_count.items(), key=lambda x: -x[1])),
        "resistances_by_count": dict(sorted(resist_count.items(), key=lambda x: -x[1])),
    }


def _tool_get_worst_matchups(ctx: _AgentContext, top_n: int = 5) -> list:
    """승률이 가장 낮은 랭커 파티 목록을 반환한다."""
    per_team = ctx.sim_result.get("per_team", [])
    worst = sorted(per_team, key=lambda x: x["win_rate"])[:top_n]
    return [
        {
            "members": [m.get("pokemon_name") for m in r["ranker_team"].get("members", [])],
            "win_rate_pct": round(r["win_rate"] * 100, 1),
        }
        for r in worst
    ]


def _tool_get_pokemon_info(ctx: _AgentContext, pokemon_name: str) -> dict:
    """포켓몬의 타입·기본 스탯을 반환한다. 교체 후보를 검토할 때 사용한다."""
    key = normalize_pokemon(pokemon_name)
    poke_data = ctx.pokemon_db.get(key) or ctx.pokemon_db.get(pokemon_name, {})
    if not poke_data:
        return {"error": f"'{pokemon_name}'을 DB에서 찾을 수 없습니다."}
    return {
        "name": pokemon_name,
        "types": poke_data.get("types", []),
        "base_stats": poke_data.get("base_stats", {}),
    }


def _tool_run_simulation_with_change(
    ctx: _AgentContext, slot_index: int, new_pokemon_name: str
) -> dict:
    """파티 슬롯을 교체 후 n=10 시뮬레이션으로 승률 변화를 추정한다."""
    from simulation.monte_carlo import simulate

    if not ctx.ranker_teams:
        return {"error": "랭커 팀 데이터 없음 — 재시뮬레이션 불가"}
    if not (0 <= slot_index < len(ctx.user_team.members)):
        return {"error": f"슬롯 {slot_index}는 유효하지 않습니다 (0~{len(ctx.user_team.members)-1})"}

    original_name = ctx.user_team.members[slot_index].pokemon_name
    new_members = list(ctx.user_team.members)
    new_member = copy.deepcopy(new_members[slot_index])
    new_member.pokemon_name = new_pokemon_name
    new_members[slot_index] = new_member

    new_team = Team(members=new_members, source="agent_test")
    result = simulate(new_team, ctx.ranker_teams, n_simulations=10)

    original_rate = ctx.sim_result.get("overall_win_rate", 0) * 100
    new_rate = result["overall_win_rate"] * 100
    return {
        "original_pokemon": original_name,
        "new_pokemon": new_pokemon_name,
        "original_win_rate_pct": round(original_rate, 1),
        "new_win_rate_pct": round(new_rate, 1),
        "change_pct": round(new_rate - original_rate, 1),
        "note": "n=10 빠른 추정 (오차 있음)",
    }


# ── 도구 디스패처 ─────────────────────────────────────────

_TOOL_HANDLERS = {
    "get_type_weaknesses":        lambda ctx, **kw: _tool_get_type_weaknesses(ctx, **kw),
    "get_party_coverage":         lambda ctx, **kw: _tool_get_party_coverage(ctx),
    "get_worst_matchups":         lambda ctx, **kw: _tool_get_worst_matchups(ctx, **kw),
    "get_pokemon_info":           lambda ctx, **kw: _tool_get_pokemon_info(ctx, **kw),
    "run_simulation_with_change": lambda ctx, **kw: _tool_run_simulation_with_change(ctx, **kw),
}


def _dispatch(ctx: _AgentContext, name: str, args: dict) -> dict:
    handler = _TOOL_HANDLERS.get(name)
    if handler is None:
        return {"error": f"알 수 없는 도구: {name}"}
    try:
        return handler(ctx, **args)
    except Exception as e:
        return {"error": str(e)}


# ── Gemini 도구 선언 ──────────────────────────────────────

def _make_tool_spec() -> types.Tool:
    return types.Tool(function_declarations=[
        types.FunctionDeclaration(
            name="get_party_coverage",
            description=(
                "파티 6마리 전체의 타입 약점·내성 마리 수를 집계한다. "
                "분석 시작 시 가장 먼저 호출해야 한다."
            ),
            parameters=types.Schema(type=types.Type.OBJECT, properties={}),
        ),
        types.FunctionDeclaration(
            name="get_type_weaknesses",
            description="특정 포켓몬의 타입 약점·내성·무효를 반환한다.",
            parameters=types.Schema(
                type=types.Type.OBJECT,
                properties={
                    "pokemon_name": types.Schema(
                        type=types.Type.STRING,
                        description="포켓몬 이름 (영어 또는 한국어)",
                    ),
                },
                required=["pokemon_name"],
            ),
        ),
        types.FunctionDeclaration(
            name="get_worst_matchups",
            description="시뮬레이션에서 승률이 가장 낮았던 상대 파티들을 반환한다.",
            parameters=types.Schema(
                type=types.Type.OBJECT,
                properties={
                    "top_n": types.Schema(
                        type=types.Type.INTEGER,
                        description="반환할 파티 수 (기본값: 5)",
                    ),
                },
            ),
        ),
        types.FunctionDeclaration(
            name="get_pokemon_info",
            description="포켓몬의 타입·기본 스탯을 반환한다. 교체 후보를 검토할 때 사용한다.",
            parameters=types.Schema(
                type=types.Type.OBJECT,
                properties={
                    "pokemon_name": types.Schema(
                        type=types.Type.STRING,
                        description="조회할 포켓몬 이름 (영어)",
                    ),
                },
                required=["pokemon_name"],
            ),
        ),
        types.FunctionDeclaration(
            name="run_simulation_with_change",
            description=(
                "파티의 특정 슬롯(0~5번)을 다른 포켓몬으로 교체 후 시뮬레이션을 실행해 "
                "승률 변화를 확인한다. 교체 제안에 근거를 붙일 때 사용한다."
            ),
            parameters=types.Schema(
                type=types.Type.OBJECT,
                properties={
                    "slot_index": types.Schema(
                        type=types.Type.INTEGER,
                        description="교체할 파티 슬롯 번호 (0부터 시작)",
                    ),
                    "new_pokemon_name": types.Schema(
                        type=types.Type.STRING,
                        description="교체할 포켓몬 이름 (영어, 예: gastrodon)",
                    ),
                },
                required=["slot_index", "new_pokemon_name"],
            ),
        ),
    ])


# ── 에이전트 실행 ─────────────────────────────────────────

def _party_summary(team: Team) -> str:
    lines = []
    for i, m in enumerate(team.members):
        lines.append(
            f"[슬롯{i}] {m.pokemon_name} | 특성:{m.ability} | 도구:{m.item} | "
            f"기술:{', '.join(m.moves)} | 성격:{m.nature} | "
            f"EV HP{m.evs.hp}/공{m.evs.attack}/방{m.evs.defense}/"
            f"특공{m.evs.sp_attack}/특방{m.evs.sp_defense}/속{m.evs.speed}"
        )
    return "\n".join(lines)


def analyze(
    user_team: Team,
    sim_result: dict,
    pokemon_db: dict,
    ranker_teams: list | None = None,
    log_callback=None,  # (message: str) -> None  — 도구 호출 로그용
) -> str:
    """
    AI Agent가 도구를 자율 호출하며 파티를 분석하고 리포트를 반환한다.

    에이전트는 다음 루프를 반복한다:
      LLM 판단 → 도구 호출 → 결과 관찰 → 다시 판단 → ... → 최종 텍스트 출력
    """
    client = genai.Client(api_key=os.environ["GEMINI_API_KEY"])
    ctx = _AgentContext(user_team, sim_result, pokemon_db, ranker_teams or [])
    tool_spec = _make_tool_spec()

    system_instruction = (
        "당신은 포켓몬 챔피언스 싱글배틀 AI 분석 에이전트입니다. "
        "주어진 도구를 직접 호출해 데이터를 수집하고 파티를 분석하세요. "
        "반드시 get_party_coverage → get_worst_matchups 순으로 먼저 호출한 뒤 "
        "필요하면 get_pokemon_info와 run_simulation_with_change로 교체안을 검증하세요. "
        "포켓몬 챔피언스 제약: 초이스밴드·초이스스펙스·라이프오브·돌격조끼 없음, "
        "초이스스카프·기합의띠·먹다남은음식·메가스톤 있음. "
        "충분한 도구 호출 후 한국어로 최종 리포트를 작성하세요."
    )

    initial_prompt = (
        f"아래 파티를 분석해주세요.\n\n"
        f"[사용자 파티]\n{_party_summary(user_team)}\n\n"
        f"[시뮬레이션 결과]\n"
        f"전체 승률: {sim_result.get('overall_win_rate', 0)*100:.1f}% "
        f"({sim_result.get('wins', 0)}승 {sim_result.get('losses', 0)}패 "
        f"{sim_result.get('draws', 0)}무 / 총 {sim_result.get('total_battles', 0)}회)\n\n"
        "도구를 활용해 상세 분석 후 파티 강점·약점·개선 제안을 한국어로 작성해주세요."
    )

    last_err = None
    for model in MODELS:
        contents = [types.Content(role="user", parts=[types.Part(text=initial_prompt)])]
        try:
            for turn in range(MAX_AGENT_TURNS):
                response = client.models.generate_content(
                    model=model,
                    contents=contents,
                    config=types.GenerateContentConfig(
                        system_instruction=system_instruction,
                        tools=[tool_spec],
                        max_output_tokens=2000,
                    ),
                )

                candidate = response.candidates[0]
                contents.append(candidate.content)

                # 도구 호출 파트 추출
                function_calls = [
                    p for p in candidate.content.parts if p.function_call
                ]

                if not function_calls:
                    # 텍스트만 반환 = 에이전트 완료
                    text_parts = [p.text for p in candidate.content.parts if p.text]
                    return "\n".join(text_parts)

                # 도구 실행
                tool_response_parts = []
                for part in function_calls:
                    fc = part.function_call
                    args = dict(fc.args)
                    print(f"  [Agent 턴{turn+1}] {fc.name}({args})")
                    if log_callback:
                        log_callback(f"[턴{turn+1}] {fc.name}({args})")
                    result = _dispatch(ctx, fc.name, args)
                    tool_response_parts.append(
                        types.Part(
                            function_response=types.FunctionResponse(
                                name=fc.name,
                                response={"result": result},
                            )
                        )
                    )
                contents.append(types.Content(role="user", parts=tool_response_parts))

            return "에이전트 최대 반복 횟수 초과"

        except Exception as e:
            last_err = e
            continue  # 다음 모델 시도

    raise RuntimeError(f"모든 Gemini 모델 호출 실패: {last_err}")


def load_pokemon_db_for_analysis() -> dict:
    path = DATA_DIR / "pokemon" / "pokemon_db.json"
    if not path.exists():
        return {}
    raw = json.loads(path.read_text(encoding="utf-8"))
    db: dict[str, dict] = {}
    for p in raw:
        en = p.get("name_en", "").lower().replace(" ", "-")
        ko = p.get("name_ko", "")
        db[en] = p
        if ko:
            db[ko] = p
    return db

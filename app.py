"""
포켓몬 챔피언스 파티 분석기 — Streamlit GUI
실행: streamlit run app.py
"""
import json
import os
from pathlib import Path

import pandas as pd
import streamlit as st
from dotenv import load_dotenv

from engine.models import EVSpread, PokemonBuild, Team
from engine.name_resolver import ITEM_KO_TO_EN
from engine.models import NATURE_MODIFIERS

load_dotenv()

# ── 페이지 설정 ──────────────────────────────────────────
st.set_page_config(
    page_title="포켓몬 챔피언스 파티 분석기",
    layout="wide",
    initial_sidebar_state="collapsed",
)

DATA_DIR = Path(__file__).parent / "data"

# ── 데이터 로더 (캐시) ────────────────────────────────────

@st.cache_data
def load_pokemon_list() -> list[str]:
    path = DATA_DIR / "pokemon" / "pokemon_db.json"
    if not path.exists():
        return []
    raw = json.loads(path.read_text(encoding="utf-8"))
    seen: set[str] = set()
    names: list[str] = []
    for p in raw:
        ko = p.get("name_ko", "")
        en = p.get("name_en", "").lower().replace(" ", "-")
        if not ko or not en:
            continue
        if en.endswith("-mega") or p.get("is_mega"):
            continue
        if ko not in seen:
            seen.add(ko)
            names.append(ko)
    return sorted(names)


@st.cache_data
def load_move_list() -> list[str]:
    path = DATA_DIR / "moves" / "moves_db.json"
    if not path.exists():
        return []
    raw = json.loads(path.read_text(encoding="utf-8"))
    return sorted({m["name_ko"] for m in raw if m.get("name_ko")})


@st.cache_data
def load_ability_list() -> list[str]:
    path = DATA_DIR / "abilities" / "abilities_db.json"
    if not path.exists():
        return []
    raw = json.loads(path.read_text(encoding="utf-8"))
    return sorted({a["name_ko"] for a in raw if a.get("name_ko")})


ITEM_LIST = ["없음"] + sorted(ITEM_KO_TO_EN.keys())
NATURE_LIST = list(NATURE_MODIFIERS.keys())
EV_STATS = [("hp", "HP"), ("attack", "공격"), ("defense", "방어"),
            ("sp_attack", "특공"), ("sp_defense", "특방"), ("speed", "속도")]

# ── 팀 빌더 헬퍼 ─────────────────────────────────────────

def _ev_total(slot: int) -> int:
    return sum(st.session_state.get(f"ev_{slot}_{s}", 0) for s, _ in EV_STATS)


def render_slot(slot: int, pokemon_list: list, move_list: list, ability_list: list):
    current = st.session_state.get(f"poke_{slot}", "선택하세요")
    label = f"**슬롯 {slot + 1}** — {current}" if current != "선택하세요" else f"**슬롯 {slot + 1}** — 미선택"

    with st.expander(label, expanded=(slot == 0)):
        # 포켓몬
        all_poke = ["선택하세요"] + pokemon_list
        st.selectbox("포켓몬", all_poke, key=f"poke_{slot}")

        col_a, col_b = st.columns(2)
        with col_a:
            st.selectbox("특성", ["없음"] + ability_list, key=f"abil_{slot}")
        with col_b:
            st.selectbox("도구", ITEM_LIST, key=f"item_{slot}")

        st.selectbox("성격", NATURE_LIST, key=f"nat_{slot}")

        # 기술
        st.markdown("**기술 (4개)**")
        all_moves = ["없음"] + move_list
        mc1, mc2 = st.columns(2)
        for i in range(4):
            with (mc1 if i % 2 == 0 else mc2):
                st.selectbox(f"기술 {i + 1}", all_moves, key=f"move_{slot}_{i}")

        # 노력치
        st.markdown("**노력치**")
        ev_cols = st.columns(3)
        for i, (stat, label_ev) in enumerate(EV_STATS):
            with ev_cols[i % 3]:
                st.number_input(label_ev, 0, 252, 0, step=4, key=f"ev_{slot}_{stat}")

        total_ev = _ev_total(slot)
        if total_ev > 508:
            st.error(f"합계 {total_ev} > 508 초과!")
        else:
            st.caption(f"노력치 합계: {total_ev} / 508")


def build_team() -> Team:
    members = []
    for slot in range(6):
        pokemon = st.session_state.get(f"poke_{slot}", "선택하세요")
        if not pokemon or pokemon == "선택하세요":
            continue

        ability = st.session_state.get(f"abil_{slot}", "없음")
        item    = st.session_state.get(f"item_{slot}", "없음")
        nature  = st.session_state.get(f"nat_{slot}", "무사")

        moves = [
            st.session_state.get(f"move_{slot}_{i}", "없음")
            for i in range(4)
        ]
        moves = [m for m in moves if m and m != "없음"][:4] or ["tackle"]

        evs = {s: st.session_state.get(f"ev_{slot}_{s}", 0) for s, _ in EV_STATS}

        members.append(PokemonBuild(
            pokemon_name=pokemon,
            ability="" if ability == "없음" else ability,
            item="" if item == "없음" else item,
            moves=moves,
            evs=EVSpread(**evs),
            nature=nature,
        ))
    return Team(members=members, source="user")


# ── 결과 렌더링 ───────────────────────────────────────────

def _win_rate_color(rate: float) -> str:
    if rate >= 70:
        return "#28a745"
    elif rate >= 50:
        return "#ffc107"
    return "#dc3545"


def render_results():
    import plotly.graph_objects as go
    import plotly.express as px

    result = st.session_state.get("sim_result")
    if result is None:
        st.info("왼쪽에서 팀을 구성하고 **시뮬레이션 시작** 버튼을 눌러주세요.")
        st.markdown("""
**사용 방법**
1. 슬롯 1~6에서 포켓몬·특성·도구·성격·기술·노력치를 선택
2. 시뮬레이션 횟수를 설정 (빠른 테스트: 20회, 정확한 결과: 100회+)
3. AI 분석 옵션 체크 (Gemini API 키 필요)
4. 시뮬레이션 시작!
        """)
        return

    wins     = result["wins"]
    losses   = result["losses"]
    draws    = result["draws"]
    total    = result["total_battles"]
    win_rate = result["overall_win_rate"] * 100
    per_team = result.get("per_team", [])

    st.subheader("시뮬레이션 결과")

    # ── 게이지 + 도넛 ──────────────────────────────────────
    col_gauge, col_donut = st.columns(2)

    with col_gauge:
        fig_gauge = go.Figure(go.Indicator(
            mode="gauge+number",
            value=win_rate,
            number={"suffix": "%", "font": {"size": 52, "color": _win_rate_color(win_rate)}},
            title={"text": "전체 승률", "font": {"size": 18}},
            gauge={
                "axis": {"range": [0, 100], "ticksuffix": "%", "tickwidth": 1},
                "bar": {"color": _win_rate_color(win_rate), "thickness": 0.3},
                "bgcolor": "white",
                "borderwidth": 0,
                "steps": [
                    {"range": [0,  40], "color": "#fde8e8"},
                    {"range": [40, 70], "color": "#fff8e1"},
                    {"range": [70, 100], "color": "#e8f5e9"},
                ],
                "threshold": {
                    "line": {"color": "#333", "width": 3},
                    "thickness": 0.8,
                    "value": 50,
                },
            },
        ))
        fig_gauge.update_layout(height=280, margin=dict(t=30, b=0, l=20, r=20))
        st.plotly_chart(fig_gauge, use_container_width=True)

    with col_donut:
        fig_donut = go.Figure(go.Pie(
            labels=["승", "패", "무"],
            values=[wins, losses, max(draws, 0)],
            hole=0.62,
            marker_colors=["#28a745", "#dc3545", "#adb5bd"],
            textinfo="label+percent",
            textfont_size=13,
            pull=[0.04, 0.04, 0],
        ))
        fig_donut.add_annotation(
            text=f"<b>{total}회</b><br>배틀",
            x=0.5, y=0.5,
            font_size=15,
            showarrow=False,
        )
        fig_donut.update_layout(
            title={"text": "승 / 패 / 무 분포", "font": {"size": 16}},
            height=280,
            margin=dict(t=50, b=0, l=20, r=20),
            showlegend=True,
            legend=dict(orientation="h", y=-0.1),
        )
        st.plotly_chart(fig_donut, use_container_width=True)

    # ── 랭커별 수평 바 차트 ─────────────────────────────────
    if per_team:
        st.subheader("랭커별 승률")

        sorted_teams = sorted(per_team, key=lambda x: x["win_rate"])
        rows = []
        for i, r in enumerate(sorted_teams, 1):
            members = [m.get("pokemon_name", "?") for m in r["ranker_team"].get("members", [])]
            rows.append({
                "순위": f"{i:02d}",
                "상대 파티 (요약)": ", ".join(members[:3]) + ("…" if len(members) > 3 else ""),
                "전체 멤버": ", ".join(members),
                "승률(%)": round(r["win_rate"] * 100, 1),
                "승": r["wins"],
                "패": r["losses"],
            })

        df_bar = pd.DataFrame(rows)
        bar_height = max(420, len(per_team) * 16)

        fig_bar = px.bar(
            df_bar,
            x="승률(%)",
            y="상대 파티 (요약)",
            orientation="h",
            color="승률(%)",
            color_continuous_scale=[
                (0.0, "#dc3545"),
                (0.4, "#ffc107"),
                (0.7, "#28a745"),
                (1.0, "#155724"),
            ],
            range_color=[0, 100],
            custom_data=["전체 멤버", "승", "패"],
            height=bar_height,
        )
        fig_bar.update_traces(
            hovertemplate=(
                "<b>%{customdata[0]}</b><br>"
                "승률: <b>%{x}%</b><br>"
                "%{customdata[1]}승 %{customdata[2]}패"
                "<extra></extra>"
            )
        )
        fig_bar.update_layout(
            coloraxis_showscale=False,
            xaxis=dict(range=[0, 100], title="승률 (%)", ticksuffix="%"),
            yaxis=dict(title="", automargin=True),
            margin=dict(l=10, r=20, t=10, b=40),
            plot_bgcolor="rgba(0,0,0,0)",
            paper_bgcolor="rgba(0,0,0,0)",
        )
        fig_bar.add_vline(x=50, line_dash="dash", line_color="#888", opacity=0.5)
        st.plotly_chart(fig_bar, use_container_width=True)

    # ── 상세 테이블 ─────────────────────────────────────────
    with st.expander("전체 매치업 상세 보기"):
        rows_table = []
        for i, r in enumerate(per_team, 1):
            members = [m.get("pokemon_name", "?") for m in r["ranker_team"].get("members", [])]
            rows_table.append({
                "#": i,
                "상대 파티": ", ".join(members),
                "승률": f"{r['win_rate'] * 100:.1f}%",
                "승": r["wins"],
                "패": r["losses"],
            })
        st.dataframe(pd.DataFrame(rows_table), use_container_width=True, hide_index=True)

    # AI 분석
    analysis = st.session_state.get("analysis")
    agent_log = st.session_state.get("agent_log", [])

    if analysis:
        st.subheader("AI 분석 리포트")
        if agent_log:
            with st.expander("Agent 도구 호출 로그", expanded=False):
                for line in agent_log:
                    st.caption(line)
        st.markdown(analysis)
    elif st.session_state.get("analysis_error"):
        st.warning(f"AI 분석 실패: {st.session_state['analysis_error']}")


# ── 메인 ─────────────────────────────────────────────────

def main():
    st.title("포켓몬 챔피언스 파티 분석기")

    pokemon_list = load_pokemon_list()
    move_list    = load_move_list()
    ability_list = load_ability_list()

    if not pokemon_list:
        st.error("데이터베이스가 없습니다. 터미널에서 먼저 실행해주세요:")
        st.code("python main.py collect\npython main.py rankers")
        return

    left, right = st.columns([4, 6], gap="large")

    # ── 왼쪽: 팀 빌더 ──────────────────────────────────────
    with left:
        st.subheader("팀 빌더")
        for slot in range(6):
            render_slot(slot, pokemon_list, move_list, ability_list)

        st.divider()
        n_sim  = st.slider("팀당 시뮬레이션 횟수", 10, 200, 20, step=10)
        run_ai = st.checkbox("AI 분석 포함 (Gemini API 키 필요)", value=bool(os.getenv("GEMINI_API_KEY")))

        simulate_clicked = st.button("시뮬레이션 시작", type="primary", use_container_width=True)

    # ── 오른쪽: 진행 & 결과 ────────────────────────────────
    with right:
        if simulate_clicked:
            team = build_team()
            filled = [i for i in range(6) if st.session_state.get(f"poke_{i}", "선택하세요") != "선택하세요"]

            if len(filled) < 6:
                st.error(f"포켓몬을 6마리 모두 선택해주세요. (현재 {len(filled)}마리)")
            else:
                ev_errors = [i for i in range(6) if _ev_total(i) > 508]
                if ev_errors:
                    st.error(f"슬롯 {[i+1 for i in ev_errors]}의 노력치 합계가 508을 초과합니다.")
                else:
                    _run_simulation(team, n_sim, run_ai)
        else:
            render_results()


def _run_simulation(team: Team, n_sim: int, run_ai: bool):
    from scraper.ranker_teams import load_ranker_teams
    from simulation.monte_carlo import simulate

    ranker_teams = load_ranker_teams()
    if not ranker_teams:
        st.error("랭커 팀 데이터가 없습니다. `python main.py rankers`를 먼저 실행해주세요.")
        return

    # ── 시뮬레이션 ──
    st.subheader("시뮬레이션 진행 중...")
    progress_bar = st.progress(0.0)
    status_text  = st.empty()

    def on_progress(current: int, total: int, name: str = ""):
        progress_bar.progress(current / total)
        label = f"진행 중... {current} / {total}"
        if name:
            label += f"  |  현재 상대: {name}"
        status_text.caption(label)

    result = simulate(team, ranker_teams, n_simulations=n_sim, progress_callback=on_progress)
    progress_bar.progress(1.0)
    status_text.caption(f"완료! {result['wins']}승 {result['losses']}패 {result['draws']}무")

    st.session_state.sim_result   = result
    st.session_state.analysis     = None
    st.session_state.analysis_error = None
    st.session_state.agent_log    = []

    # ── AI 분석 ──
    if run_ai:
        from analyzer.party_analyzer import analyze, load_pokemon_db_for_analysis

        pokemon_db = load_pokemon_db_for_analysis()
        log_lines: list[str] = []

        with st.status("AI Agent 분석 중...", expanded=True) as ai_status:
            ai_log_area = st.empty()

            def on_agent_log(msg: str):
                log_lines.append(f"🔧 {msg}")
                ai_log_area.markdown("\n\n".join(log_lines))

            try:
                analysis = analyze(
                    team, result, pokemon_db,
                    ranker_teams=ranker_teams,
                    log_callback=on_agent_log,
                )
                st.session_state.analysis  = analysis
                st.session_state.agent_log = log_lines
                ai_status.update(label="AI 분석 완료", state="complete", expanded=False)
            except Exception as e:
                st.session_state.analysis_error = str(e)
                ai_status.update(label=f"AI 분석 실패: {e}", state="error", expanded=False)

    st.rerun()


if __name__ == "__main__":
    main()

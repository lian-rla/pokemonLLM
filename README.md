# Pokemon Champions Party Analyzer

포켓몬 챔피언스 싱글배틀 파티 분석 도구입니다.  
몬테카를로 시뮬레이션으로 내 파티를 랭커 파티들과 수백 회 대결시켜 승률을 계산하고, Gemini AI가 파티의 강점/약점을 분석해 줍니다.

## 스크린샷

### 초기 화면 — 팀 빌더
포켓몬·특성·도구·성격·기술·노력치를 드롭다운으로 선택합니다.

![초기 화면](docs/screenshot_main.png)

### 시뮬레이션 결과 — 승률 차트
전체 승률 게이지, 승/패/무 도넛 차트, 랭커별 색상 그라데이션 바 차트를 제공합니다.

![결과 차트](docs/screenshot_results_charts.png)

![랭커별 승률](docs/screenshot_results_bar.png)

## 주요 기능

- **몬테카를로 시뮬레이션**: 내 파티 vs 랭커 56팀, 팀당 N회 반복 배틀 → 전체 승률 산출
- **규칙 기반 배틀 엔진**: 턴제 싱글배틀 (속도순, 교체, 메가진화, 상태이상, 급소 등 구현)
- **6선3 선출 시스템**: 팀 프리뷰에서 상대 파티를 보고 최적 3마리 자동 선출
- **한국어 완전 지원**: 포켓몬/기술/도구/특성을 한국어 또는 영어로 입력 가능
- **Gemini AI 분석**: 시뮬레이션 결과를 바탕으로 파티 강점·약점·개선안 텍스트 리포트 생성
- **데이터 자동 수집**: smartnuo API + PokeAPI로 포켓몬·기술·특성 DB 자동 구축

## 요구사항

- Python 3.11+
- Gemini API 키 ([Google AI Studio](https://aistudio.google.com)에서 무료 발급)

## 설치

```bash
# 1. 저장소 클론
git clone https://github.com/your-username/pokemon-champions-analyzer.git
cd pokemon-champions-analyzer

# 2. 가상환경 생성 및 패키지 설치
python -m venv .venv
.venv\Scripts\activate      # Windows
# source .venv/bin/activate  # macOS/Linux

pip install -r requirements.txt

# 3. API 키 설정
copy .env.example .env      # Windows
# cp .env.example .env       # macOS/Linux
# .env 파일을 열고 본인의 Gemini API 키를 입력
```

## 초기 데이터 수집 (최초 1회)

```bash
# 포켓몬·기술·특성·도구·메가폼 DB 구축 (약 10~20분 소요)
python main.py collect

# 랭커 파티 데이터 수집
python main.py rankers
```

> 수집된 데이터는 `data/` 폴더에 저장됩니다.  
> 용량이 크므로 `.gitignore`에 포함되어 있습니다 — 저장소에는 포함되지 않습니다.

## 사용법

### 파티 분석 (JSON 파일)

```bash
python main.py analyze my_team.json 20
#                       ↑파티파일   ↑팀당 시뮬레이션 횟수 (기본값: 200)
```

결과는 `results/last_analysis.json`에 저장됩니다.

### 파티 분석 (직접 입력)

```bash
python main.py analyze
# 포켓몬 이름, 기술, 도구, 노력치 등을 대화형으로 입력
```

### 파티 JSON 포맷

영어와 한국어를 모두 지원합니다.

**영어 입력** (`example_team.json`):
```json
{
  "members": [
    {
      "pokemon_name": "garchomp",
      "ability": "rough-skin",
      "item": "rocky-helmet",
      "moves": ["earthquake", "dragon-claw", "stone-edge", "swords-dance"],
      "evs": {"hp": 4, "attack": 252, "defense": 0, "sp_attack": 0, "sp_defense": 0, "speed": 252},
      "nature": "고집"
    }
  ]
}
```

**한국어 입력** (`example_team_korean.json`):
```json
{
  "members": [
    {
      "pokemon_name": "한카리아스",
      "ability": "거친피부",
      "item": "부드러운모래",
      "moves": ["지진", "역린", "스텔스록", "불꽃엄니"],
      "evs": {"hp": 4, "attack": 252, "defense": 0, "sp_attack": 0, "sp_defense": 0, "speed": 252},
      "nature": "고집"
    }
  ]
}
```

**노력치(EV) 입력 방식**
- 표준 (0~252): 그대로 입력
- op.gg 방식 (0~32): 자동 감지 후 ×8 변환

> **6마리 등록 필수**: 팀 프리뷰에서 상대 파티를 보고 3마리를 선출하는 구조입니다.

### 랭커 팀 직접 등록 (Showdown 포맷)

Showdown 형식의 텍스트 파일을 `ranker_data/` 폴더에 넣은 뒤:
```bash
python main.py import
# 또는 특정 파일만
python main.py import ranker_data/my_ranker.txt
```

## 프로젝트 구조

```
pokemon_LLM/
├── main.py                  # CLI 진입점
├── requirements.txt
├── .env                     # API 키
├── .env.example             # API 키 입력 템플릿
├── example_team.json        # 예시 파티 (영어)
├── example_team_korean.json # 예시 파티 (한국어)
│
├── engine/                  # 배틀 엔진
│   ├── battle.py            # 싱글배틀 시뮬레이터 (턴제 규칙 기반)
│   ├── damage_calc.py       # Gen 9 데미지 계산식
│   ├── models.py            # 데이터 모델 (PokemonBuild, Team, EVSpread 등)
│   ├── type_chart.py        # 타입 상성표
│   ├── name_resolver.py     # 한국어↔영문 이름 변환
│   └── mega.py              # 메가진화 데이터
│
├── simulation/
│   └── monte_carlo.py       # 몬테카를로 시뮬레이션 루프
│
├── scraper/                 # 데이터 수집
│   ├── champions_data.py    # 포켓몬·기술·특성 DB 구축 (smartnuo + PokeAPI)
│   └── ranker_teams.py      # 랭커 파티 수집
│
├── analyzer/
│   └── party_analyzer.py    # Gemini AI 분석 (시뮬레이션 결과 → 텍스트 리포트)
│
└── data/                    # 수집된 DB (gitignore)
    ├── pokemon/pokemon_db.json
    ├── moves/moves_db.json
    ├── abilities/abilities_db.json
    └── ranker_teams.json
```

## 데이터 출처

- **포켓몬·기술·특성**: [PokeAPI](https://pokeapi.co) + [smartnuo](https://smartnuo.com) (챔피언스 전용 기술 목록)
- **랭커 파티**: 게임 내 랭킹 데이터 수동 수집
- **AI 분석**: Google Gemini API (gemini-2.0-flash-lite / 1.5-flash)



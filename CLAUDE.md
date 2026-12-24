# 대구가톨릭대 AI 학사 도우미

`../sugang`(수강계획 도우미)을 복사해 시작한 프로젝트다. 여기에 규정 근거로 답하는 AI 상담을 더한다. 기획과 진행 단계: `docs/plan.md`.
파이썬 패키지 이름은 `sugang` 그대로 쓴다.

## 목표
대구가톨릭대학교 학생들이 많이 쓰는 수강계획 도우미를 만든다.
1. 이수 현황 체크 → 2. 졸업요건 판정 → 3. 남은 학기 수강계획 추천
- 현재 범위: 4년제 학과·전공 약 80곳(편람에 과목표와 [별표1] 기준표 행이 있는 곳), 2020~2026학번. 기본 학과는 컴퓨터공학전공.
  - 빠진 곳(이유는 `data/curriculum/<학번>/departments.json`의 skipped): 5·6년제(건축학·의학·약학), 연계·융합전공, 과목표 없는 자율전공 등.
  - 학과지정요건(졸업인증): 학사공지 <표2>의 대상 학과 41곳만 있고(나머지 학과는 요건 없음), 적용 학번부터 보인다. 36곳은 영역별 인정 항목까지, 5곳(IT운영관리·무용·보건안전·미래자동차·생활체육)은 세부 항목을 못 찾아 "학과지정요건" 한 칸을 직접 체크한다.
  - 2019학번 이전은 교양 체계(교양필수 영역·학부 이름 IT공학부)가 달라 지원하지 않는다.

## 현재 상태
- **모바일 친화 웹 앱**이 주 화면이다(FastAPI + 정적 HTML/JS). 근거: 원본 저장소의 `../sugang/docs/research/competitors.md`.
  - 화면 6개: 홈 / 이수 입력 / 졸업요건 / 학기 플랜 / 과목 찾기 / AI 상담
  - 서버는 계산만 한다. 이수내역은 브라우저 localStorage에만 저장하고 서버에 남기지 않는다.
- tkinter 앱(`gui.py`)은 판정 로직 확인용으로 남겨 둔다.
- 판정·계획 로직(`data.py`, `checker.py`, `planner.py`)은 UI와 분리한다. 화면 쪽(JS)에 판정 로직을 다시 만들지 않는다.
- 아직 없는 것: e-Advisor 성적표 실제 형식 확인(붙여넣기는 과목번호·과목명 기준으로만 동작), 수업 시간(요일·교시) 데이터와 시간표 그리드, 대체과목, 복수·부전공 판정, 실제 배포(구성은 있음).

## 명령어
```
uv run sugang-web [--port 8000]                  # 웹 앱 실행 → http://127.0.0.1:8000
uv run sugang [--year 2026]                      # tkinter 앱 실행
uv run sugang-mcp                                # MCP 서버(stdio). 보통은 플러그인이 띄운다
uv run sugang-cli {depts,req,search,check,plan,web,gui,mcp} ...  # 명령줄 도구 (-h로 도움말)
uv run python scripts/eval_sheet.py {export,import}  # 평가 문항 확인표 만들기 / 확인 결과 반영
uv run pytest                                    # 테스트
uv run python scripts/fetch_dcu.py [--years 2026] [--dept 경영학과] [--refresh]  # 학교 자료 다시 받기 (HWP 변환에 uvx 사용)
```

## 구조
- `server.py`·`vercel.json`·`.vercelignore`: 배포 구성(Vercel, DB 없음). 자료는 앱과 함께 올린다. 보안·캐시 헤더는 `web.py`에 있다. `data/user`와 `.env`는 절대 올리지 않는다
- `src/sugang/data.py`: 교육과정·요건 데이터 읽기, 사용자 상태(`UserState`) 저장
- `src/sugang/transitions.py`: 이전 학번 경과조치(대신 들을 과목, 이수하지 않아도 되는 과목). 근거 부칙을 머리말에 적는다. `load_catalog`가 새 과목을 교양 목록에 더한다
- `src/sugang/checker.py`: 졸업요건 판정 (`evaluate`). 각 요건에 채울 수 있는 과목(`candidates`)도 돌려준다.
- `src/sugang/planner.py`: 남은 학기 자동 배치 (`suggest`: 요건 과목만)와 추천 플랜 (`recommend`: 졸업학점까지 학기별로 고르게 + 과목별 이유). 칸은 1-1 ~ 4-2, 개설 학기·학기당 최대학점과 이어 듣는 과목 순서(Ⅰ → Ⅱ, `series`)를 지킨다.
- `src/sugang/web.py`: API(`/api/years`, `/api/catalog/{학번}`, `/api/departments`, `/api/evaluate`, `/api/suggest`, `/api/recommend`; 학과는 `dept` 인자, 기본 컴퓨터공학전공)와 화면 서빙
- `src/sugang/static/`: 웹 화면. 빌드 도구 없음
  - `app.js` 화면 로직, `transcript.js` 성적표 붙여넣기·사진 글자 해석(브라우저 안에서만. 사진 OCR은 Tesseract.js를 CDN에서 불러와 브라우저에서 실행), `sw.js` 서비스 워커(`/sw.js`로 서빙), `manifest.webmanifest`·아이콘(PWA)
- `src/sugang/gui.py`: tkinter 화면
- `src/sugang/service.py`: CLI·MCP 공용 기능 5개(list_departments, get_requirements, search_courses, check_graduation, recommend_plan). checker·planner를 감싸 dict로 돌려주고, 과목명도 과목번호로 맞춘다. 잘못된 입력은 `SugangError`
- `src/sugang/mcp_server.py`: service 함수를 MCP 도구로 등록(SugangError → ToolError) · `src/sugang/cli.py`: 같은 기능의 명령줄 도구(`sugang-cli`, 사람이 읽는 출력 / `--json`)
- Claude Code 플러그인(`plugins/`)은 원본 `../sugang`에만 있다. 설치된 플러그인과 이름이 겹치지 않게 가져오지 않았다.
- `scripts/fetch_dcu.py`: 교육과정편람 수집과 정리 · `scripts/fetch_rules.py`: 학칙·학사안내·운영기준을 조항으로 정리
- `src/sugang/rules.py`: 규정 조항 읽기와 검색(BM25, 외부 API 없음). `search(질문, 학번)`은 그 학번에 적용되는 조항만 돌려준다
- `src/sugang/advisor.py`: AI 상담(`/api/chat`). Gemini를 httpx로 부른다. 학번·학과·이수내역은 서버가 넣고 도구 인자로 두지 않는다. 답변은 `problems()`(출처·숫자)와 `left_out()`(빠뜨린 필수 과목) 검사를 거친다. 질문·답변을 저장하거나 로그에 남기지 않는다
  - 무료 등급만 쓴다(사용자 결정, 2026-12-23). 유료 기능·유료 전용 모델을 넣지 않는다. 테스트는 가짜 모델로 하고 외부로 요청하지 않는다
- `scripts/eval_run.py`: 평가 문항을 실제 상담에 물어 `eval/runs/`(커밋 안 함)에 남긴다. `--set holdout --mode A,B,C`는 따로 만든 문항(`eval/holdout.json`, 2차는 `holdout2`)으로 AI만/검색만/실제 상담을 비교한다. 결과와 한계: `docs/evaluation.md`. 무료 한도는 모델마다 하루 500회
- `data/rules/articles.jsonl`: 규정 조항(출처·개정일·적용 학번 포함). 손으로 고치지 않고 `fetch_rules.py`로 다시 만든다. 설명은 `docs/references.md`
- `eval/`: 평가 문항 `cases.json`(정답·근거 원문·`code_gap`), 가상 학생 `profiles.json`. `scripts/eval_sheet.py export|import`로 확인표(`review.csv`, 커밋 안 함)를 만들고 읽는다. 정답은 사람이 확인한 뒤에만 확정한다
- `data/raw/<학번>/`: 원본(교양·기준표 HWP, `majors/<학과>.html` 학과 페이지의 표)
- `data/curriculum/<학번>/`: `general_courses.csv`(교양, 공통), `majors/<학과>.csv`(학부 1학년 공통 과목 포함), `departments.json`(지원 학과·빠진 학과)
- `data/requirements/<학번>/<학과>.toml`: 학점 기준 · `data/requirements/certification.toml`: 졸업인증(`[department."<학과>"]`의 `applies_from_year`, `[[areas]]` name·required·options·exempts_others, 학과별 `social_service` 덮어쓰기) · `data/user/`: 개인 이수내역
- `docs/references.md`: 자료 출처, 졸업요건 요약 · `docs/research/`: 다른 학과 조사

## 데이터 규칙
- `data/raw`, `data/curriculum`, `data/requirements/<학번>/`은 손으로 고치지 않는다. 고칠 일이 있으면 `fetch_dcu.py`를 고쳐 다시 생성한다.
- `data/requirements/certification.toml`만 손으로 관리한다. 바꿀 때는 출처와 확인 날짜를 주석으로 남긴다.
- `data/user/`(개인 이수내역)는 커밋하지 않는다(.gitignore에 등록됨).

## 도메인 규칙 (근거: docs/references.md)
- 교육과정은 입학년도 기준이다. 전과·재입학 시에는 그 시점 학년의 교육과정을 따르지만, 교양필수는 최초 입학년도 기준이다.
- 전공학점 = 전공필수 + 전공선택 + 크로스리스팅(재학 중 21학점까지). 교직 과목은 전공학점이 아니다.
- 전공필수 과목은 모두 이수해야 한다(1학년 학부 과목 포함).
- 같은 과목이 다른 과목번호로 개설될 수 있다(예: 사이버강좌). 판정은 과목번호만으로 하지 말고 이름이나 영역을 함께 본다.
- 졸업인증제(사회봉사 + 학과지정요건)는 학점과 별개의 졸업요건이다. 자동 판정하지 않고 학생이 직접 체크한다.
- 2020~2024학번 균형교양은 합계가 아니라 소속계열 2학점 + 타계열 4학점으로 나눠 판정한다(학번별 차이는 `docs/references.md`).
- 수준별 분반(초급/중급/고급)은 같은 과목으로 보고, 자동 계획에서 하나만 고른다.

## 작업 규칙
- 사용자와는 한국어로 대화하고, 질문도 한국어로 한다.
- 학교 사이트에서 로그인이 필요하면 Orca 브라우저를 열어 두고, 로그인은 사용자가 직접 한다.
- 학생 개인정보(성적, 학번 등)는 외부 서비스로 보내지 않는다. 웹 앱도 이수내역을 서버에 저장하지 않는다.
  - 예외는 AI 상담뿐이다. 학생이 동의하면 질문, 입학년도, 학과, 필요한 판정 결과(과목 포함)만 Gemini로 보낸다. 성적과 전체 학번은 보내지 않는다. 보내는 항목이 바뀌면 동의 화면(`renderChat`)도 고친다.
  - 성적표 사진도 마찬가지다. 외부 OCR·AI API를 쓰지 않고 브라우저 안에서 인식한다.
- 화면에는 "학교 공식 서비스 아님, 최종 확인은 e-Advisor" 안내를 유지한다.
- 브라우저로 화면을 시험할 때는 사용자가 쓰는 포트(8000)의 localStorage를 지우지 않는다. 다른 포트에 테스트 서버를 띄워 쓴다.

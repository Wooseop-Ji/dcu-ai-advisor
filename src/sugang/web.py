"""웹 서버: 판정(checker)과 계획(planner)을 JSON API로 내보내고 화면(static/)을 서빙한다.

이수내역은 서버에 저장하지 않는다. 브라우저가 요청마다 보내고, 서버는 계산만 해서 돌려준다.
"""

from __future__ import annotations

import os
from dataclasses import asdict
from functools import lru_cache
from pathlib import Path
from typing import Annotated, Literal

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from . import advisor, planner
from .checker import Report, evaluate
from .data import DEFAULT_DEPT, Catalog, UserState, available_years, departments, load_catalog

STATIC = Path(__file__).parent / "static"

app = FastAPI(title="수강계획 도우미", docs_url=None, redoc_url=None)


CDN = "https://cdn.jsdelivr.net"  # 글꼴과 사진 글자 인식(Tesseract.js)을 받는 곳. 다른 외부 주소는 막는다
SECURITY_HEADERS = {
    "Content-Security-Policy": "; ".join([
        "default-src 'self'",
        f"script-src 'self' {CDN} blob: 'wasm-unsafe-eval'",
        "worker-src 'self' blob:",
        f"style-src 'self' {CDN} 'unsafe-inline'",
        f"font-src 'self' {CDN}",
        "img-src 'self' blob: data:",
        f"connect-src 'self' {CDN} blob: data:",
        "object-src 'none'", "base-uri 'none'", "form-action 'self'", "frame-ancestors 'none'",
    ]),
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "strict-origin-when-cross-origin",
    "Permissions-Policy": "microphone=(), geolocation=()",
}


@app.middleware("http")
async def response_headers(request, call_next):
    """보안 헤더와 캐시 규칙을 붙인다.

    - 화면 파일과 교육과정 자료(GET): 브라우저는 매번 새로 확인하고(배포 후 예전 JS가 남지 않게), CDN은 1시간 보관한다.
    - 판정·상담(POST)·상태 확인·오류: 이수내역이 어디에도 남지 않도록 저장을 금지한다.
    """
    response = await call_next(request)
    response.headers.update(SECURITY_HEADERS)
    shared = request.method in ("GET", "HEAD") and response.status_code in (200, 304) and request.url.path not in ("/api/health", "/api/chat")
    response.headers["Cache-Control"] = "no-cache" if shared else "no-store"
    if shared:
        response.headers["CDN-Cache-Control"] = "public, max-age=3600"
    return response


class StateIn(BaseModel):
    year: int
    dept: str = Field(DEFAULT_DEPT, max_length=60)
    taken: list[str] = Field(default_factory=list, max_length=500)
    extra_credits: float = Field(0, ge=0, le=200)
    cert: dict[str, bool] = Field(default_factory=dict, max_length=500)
    plan: dict[str, Annotated[list[str], Field(max_length=200)]] = Field(default_factory=dict, max_length=len(planner.SLOTS))


class SuggestIn(StateIn):
    start: str = "1-1"
    max_credits: float = Field(planner.MAX_CREDITS, ge=3, le=24)


@lru_cache(maxsize=64)
def catalog(year: int, dept: str = DEFAULT_DEPT) -> Catalog:
    if year not in available_years(dept):
        raise HTTPException(404, f"{year}학번 {dept} 교육과정 자료가 없습니다")
    return load_catalog(year, dept)


@lru_cache
def dept_list() -> list[dict]:
    """단과대학 순서를 편람 순서대로 두고, 학과마다 자료가 있는 학번 목록을 붙인다."""
    return [{"name": name, **info} for name, info in departments().items()]


def to_state(body: StateIn) -> UserState:
    return UserState(body.year, set(body.taken), body.extra_credits, dict(body.cert))


def report_json(r: Report) -> dict:
    return {
        "ok": r.ok,
        "groups": [{"name": name, "checks": [{**asdict(c), "ok": c.ok} for c in checks]}
                   for name, checks in r.groups.items()],
    }


@app.get("/api/health")
def health() -> dict:
    """가동 감시용. 자료 파일을 실제로 읽을 수 있을 때만 200을 돌려준다."""
    try:
        cat = catalog(available_years()[-1])
    except (OSError, IndexError, KeyError, ValueError) as e:
        raise HTTPException(503, "교육과정 자료를 읽지 못했습니다") from e
    return {"ok": True, "latest_year": cat.year, "departments": len(departments())}


@app.get("/api/years")
def years(dept: str = DEFAULT_DEPT) -> list[int]:
    return available_years(dept)


@app.get("/api/departments")
def get_departments() -> list[dict]:
    return dept_list()


@app.get("/api/catalog/{year}")
def get_catalog(year: int, dept: str = DEFAULT_DEPT) -> dict:
    cat = catalog(year, dept)
    return {
        "year": year,
        "dept": dept,
        "courses": [{**asdict(c), "offered": [planner.offered(c, 1), planner.offered(c, 2)],
                     "rec": planner.recommended_slot(c)} for c in cat.majors + cat.generals],
        "credits": cat.credits,
        "certification": cat.certification,
        "slots": planner.SLOTS,
    }


@app.post("/api/evaluate")
def post_evaluate(body: StateIn) -> dict:
    cat = catalog(body.year, body.dept)
    state = to_state(body)
    return {
        "current": report_json(evaluate(cat, state)),
        "planned": report_json(evaluate(cat, planner.planned_state(state, body.plan))),
    }


class RecommendIn(SuggestIn):
    focus: str = Field("balanced", pattern="^(balanced|major)$")


@app.post("/api/recommend")
def post_recommend(body: RecommendIn) -> dict:
    """졸업까지 학기별 추천 플랜(이유 포함). 저장하지 않고 미리보기로만 돌려준다."""
    s = planner.recommend(catalog(body.year, body.dept), to_state(body), body.plan, body.start, body.max_credits, body.focus)
    return asdict(s)


@app.post("/api/suggest")
def post_suggest(body: SuggestIn) -> dict:
    s = planner.suggest(catalog(body.year, body.dept), to_state(body), body.plan, body.start, body.max_credits)
    return asdict(s)


class ChatTurn(BaseModel):
    role: Literal["user", "model"]
    text: str = Field(max_length=2000)


class ChatIn(StateIn):
    question: str = Field(min_length=1, max_length=advisor.MAX_QUESTION)
    history: list[ChatTurn] = Field(default_factory=list, max_length=advisor.MAX_HISTORY)
    start: Literal[*planner.SLOTS] = "1-1"
    max_credits: float = Field(planner.MAX_CREDITS, ge=3, le=24)
    consent: Literal[True]  # 외부 AI로 보내는 것에 동의했을 때만 받는다


chat_limit = advisor.RateLimiter()


def client_ip(request: Request) -> str:
    """횟수 제한용 주소. 헤더는 Vercel이 직접 채우는 환경에서만 믿는다(다른 곳에서는 꾸며 낼 수 있다)."""
    if os.environ.get("VERCEL") and (ip := request.headers.get("x-vercel-forwarded-for")):
        return ip.split(",")[0].strip()
    return request.client.host if request.client else "?"


@app.get("/api/chat")
def chat_status() -> dict:
    """AI 상담을 쓸 수 있는지. 키가 없으면 화면에서 안내만 보여 준다."""
    return {"enabled": advisor.enabled(), "paid": advisor.paid()}


@app.post("/api/chat")
def post_chat(body: ChatIn, request: Request) -> dict:
    """규정과 판정 결과를 근거로 답한다. 질문·답변·이수내역은 저장하지 않는다."""
    if not advisor.enabled():
        raise HTTPException(503, "AI 상담이 아직 준비되지 않았어요. 졸업요건과 학기 플랜은 그대로 쓸 수 있어요.")
    if not body.question.strip():
        raise HTTPException(422, "질문을 입력해 주세요")
    cat = catalog(body.year, body.dept)
    if wait := chat_limit.check(client_ip(request)):
        raise HTTPException(429, wait)
    student = advisor.Student(cat, to_state(body), body.plan, body.start, body.max_credits)
    try:
        return advisor.ask(student, body.question, [h.model_dump() for h in body.history])
    except advisor.AdvisorError as e:
        raise HTTPException(502, str(e)) from e


app.mount("/static", StaticFiles(directory=STATIC), name="static")


@app.get("/")
def index() -> FileResponse:
    return FileResponse(STATIC / "index.html")


@app.get("/sw.js")
def service_worker() -> FileResponse:
    """서비스 워커는 사이트 전체(/)를 맡아야 하므로 루트 경로에서 내보낸다."""
    return FileResponse(STATIC / "sw.js", media_type="text/javascript")


ENV_FILE = Path(__file__).resolve().parents[2] / ".env"


def load_env(path: Path = ENV_FILE) -> None:
    """프로젝트 루트의 .env(KEY=VALUE)를 읽어 환경변수로 둔다. 이미 있는 환경변수는 덮어쓰지 않는다."""
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip("\"'"))


def main() -> None:
    import argparse

    import uvicorn

    load_env()
    ap = argparse.ArgumentParser(prog="sugang-web", description="수강계획 도우미 웹 서버")
    ap.add_argument("--host", default=os.environ.get("SUGANG_HOST", "127.0.0.1"))
    ap.add_argument("--port", type=int, default=int(os.environ.get("SUGANG_PORT", "8000")))
    a = ap.parse_args()
    print(f"브라우저에서 http://{a.host}:{a.port} 를 여세요")
    uvicorn.run(app, host=a.host, port=a.port)

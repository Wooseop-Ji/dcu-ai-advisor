"""판정·계획 기능을 사람·프로그램이 쓰기 좋은 dict로 돌려준다. CLI(cli.py)와 MCP 서버(mcp_server.py)가 함께 쓴다.

checker·planner를 감싸기만 하고, 이수내역은 인자로만 받아 저장하지 않는다.
"""

from __future__ import annotations

from functools import lru_cache

from . import planner
from .checker import evaluate
from .data import DEFAULT_DEPT, Catalog, Course, UserState, available_years, departments, load_catalog

NOTICE = "학교 공식 서비스 아님. 최종 확인은 e-Advisor(학적 → 졸업)에서 하세요."
TOOLS = ["list_departments", "get_requirements", "search_courses", "check_graduation", "recommend_plan"]


class SugangError(ValueError):
    """잘못된 학번·학과·인자. 메시지는 그대로 사용자에게 보여 줄 수 있다."""


@lru_cache(maxsize=64)
def _catalog(year: int, dept: str) -> Catalog:
    if dept not in departments():
        raise SugangError(f"'{dept}' 학과 자료가 없습니다. 학과 목록(depts)으로 이름을 확인하세요.")
    if year not in available_years(dept):
        raise SugangError(f"{year}학번 {dept} 교육과정 자료가 없습니다. 있는 학번: {available_years(dept)}")
    return load_catalog(year, dept)


def _norm(s: str) -> str:
    return "".join(s.split()).lower()


def _resolve(cat: Catalog, items: list[str]) -> tuple[set[str], list[str]]:
    """과목번호 또는 과목명 → 과목번호. 못 찾은 항목은 따로 돌려준다."""
    by_code = cat.by_code()
    by_name: dict[str, str] = {}
    for c in cat.majors + cat.generals:
        by_name.setdefault(_norm(c.name), c.code)
    codes, unknown = set(), []
    for raw in items:
        x = raw.strip()
        if not x:
            continue
        if x in by_code:
            codes.add(x)
        elif _norm(x) in by_name:
            codes.add(by_name[_norm(x)])
        else:
            unknown.append(x)
    return codes, unknown


def _course(c: Course) -> dict:
    d = {"code": c.code, "name": c.name, "credits": c.credits, "category": c.category}
    if c.year:
        d["grade"] = c.year
    if c.semester:
        d["semester"] = c.semester
    if c.section:
        d["section"] = c.section
    return d


def _names(cat: Catalog, codes: list[str], limit: int = 15) -> list[str]:
    by_code = cat.by_code()
    out = [f"{by_code[c].name}({c}, {planner.g(by_code[c].credits)}학점)" if c in by_code else c for c in codes[:limit]]
    if len(codes) > limit:
        out.append(f"… 외 {len(codes) - limit}과목")
    return out


def list_departments(year: int | None = None) -> dict:
    """지원하는 학과 목록. year를 주면 그 학번 편람에 있는 학과만 돌려준다.

    Args:
        year: 입학년도(학번). 예: 2024. 생략하면 모든 학과와 학과별 지원 학번.
    """
    items = [{"name": n, "college": i["college"], "school": i["school"], "years": i["years"]}
             for n, i in departments().items() if year is None or year in i["years"]]
    return {"count": len(items), "departments": items}


def get_requirements(year: int, dept: str = DEFAULT_DEPT) -> dict:
    """학번·학과의 졸업 학점 기준과 졸업인증제(사회봉사·학과지정요건) 항목.

    Args:
        year: 입학년도(학번)
        dept: 학과·전공 이름 (예: 컴퓨터공학전공, 경영학과)
    """
    cat = _catalog(year, dept)
    cert = cat.certification
    d = cert.get("department", {})
    applies = bool(d) and year >= d.get("applies_from_year", 0)
    return {
        "year": year, "dept": dept,
        "credits": cat.credits,
        "social_service": cert.get("social_service", {}),
        "department_requirement": d if applies else None,
        "department_requirement_note": (
            None if applies else
            f"{d.get('applies_from_year')}학번부터 적용이라 해당 없음" if d else "이 학과는 학과지정요건 없음"),
        "notice": NOTICE,
    }


def search_courses(year: int, dept: str = DEFAULT_DEPT, query: str = "", category: str = "",
                   limit: int = 30) -> dict:
    """교육과정 과목 찾기(전공·교양).

    Args:
        year: 입학년도(학번)
        dept: 학과·전공 이름
        query: 과목명·과목번호·교양 영역 일부 (빈칸이면 전체)
        category: 전공필수 / 전공선택 / 크로스리스팅 / 교직 / 교양 중 하나로 거르기 (빈칸이면 전체)
        limit: 최대 개수 (1~200)
    """
    cat = _catalog(year, dept)
    q = _norm(query)
    hits = [c for c in cat.majors + cat.generals
            if (not category or c.category == category)
            and (not q or q in _norm(c.name) or q in c.code or q in _norm(c.section) or q in _norm(c.area))]
    limit = max(1, min(limit, 200))
    return {"total": len(hits), "courses": [_course(c) for c in hits[:limit]]}


def check_graduation(year: int, taken: list[str], dept: str = DEFAULT_DEPT, extra_credits: float = 0,
                     cert: dict[str, bool] | None = None) -> dict:
    """이수한 과목으로 졸업요건(총 학점·전공·교양·졸업인증제)을 판정한다. 저장하지 않는다.

    Args:
        year: 입학년도(학번)
        taken: 이수한 과목의 과목번호 또는 과목명 목록
        dept: 학과·전공 이름
        extra_credits: 목록에 없는 과목(일반선택, 타 학과 과목 등)으로 딴 학점
        cert: 졸업인증 직접 체크 항목 {"social_service": true, "area1.0": true, ...}.
              키는 get_requirements의 학과지정요건 영역 순서(area<영역번호 1부터>.<항목번호 0부터>)
    """
    cat = _catalog(year, dept)
    codes, unknown = _resolve(cat, taken)
    report = evaluate(cat, UserState(year, codes, extra_credits, dict(cert or {})))
    groups = []
    for name, checks in report.groups.items():
        groups.append({"group": name, "checks": [{
            "label": c.label, "ok": c.ok,
            "earned": c.earned, "required": c.required,
            **({"detail": c.detail} if c.detail else {}),
            **({"missing": _names(cat, c.missing)} if c.missing else {}),
            **({"can_fill_with": _names(cat, c.candidates, 8)} if c.candidates and not c.ok else {}),
            **({"self_check_key": c.self_key} if c.self_key else {}),
        } for c in checks]})
    return {"all_ok": report.ok, "groups": groups, "matched_courses": len(codes),
            "unknown_courses": unknown, "notice": NOTICE}


def recommend_plan(year: int, taken: list[str], dept: str = DEFAULT_DEPT, start: str = "1-1",
                   max_credits: float = planner.MAX_CREDITS, focus: str = "balanced",
                   extra_credits: float = 0) -> dict:
    """졸업까지 남은 학기별 추천 수강계획(과목별 이유 포함). 저장하지 않는다.

    Args:
        year: 입학년도(학번)
        taken: 이미 이수한 과목의 과목번호 또는 과목명 목록
        dept: 학과·전공 이름
        start: 계획을 시작할 학기 칸 "학년-학기" (1-1 ~ 4-2). 예: 3학년 1학기부터면 "3-1"
        max_credits: 학기당 최대 학점 (3~24)
        focus: "balanced"(전공·교양 고르게) 또는 "major"(전공선택 먼저)
        extra_credits: 목록에 없는 과목으로 딴 학점
    """
    if start not in planner.SLOTS:
        raise SugangError(f"start는 {planner.SLOTS} 중 하나여야 합니다")
    if focus not in ("balanced", "major"):
        raise SugangError("focus는 balanced 또는 major")
    cat = _catalog(year, dept)
    codes, unknown = _resolve(cat, taken)
    s = planner.recommend(cat, UserState(year, codes, extra_credits, {}), {}, start,
                          max(3.0, min(max_credits, 24.0)), focus)
    by_code = cat.by_code()
    semesters = []
    for slot in planner.SLOTS:
        items = [c for c in s.plan.get(slot, []) if c in by_code]
        if not items:
            continue
        semesters.append({
            "semester": planner.slot_label(planner.SLOTS.index(slot)),
            "credits": sum(by_code[c].credits for c in items),
            "courses": [{**_course(by_code[c]), "reason": s.reasons.get(c, "")} for c in items],
        })
    return {"semesters": semesters,
            "unplaced": _names(cat, s.unplaced, 30),
            "elective_credits_still_needed": s.elective_needed,
            "unknown_courses": unknown, "notice": NOTICE}

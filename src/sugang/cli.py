"""명령줄 도구(sugang-cli): 웹 앱·MCP 서버와 같은 기능을 터미널에서 쓴다.

    sugang-cli depts --year 2024
    sugang-cli req 2024 --dept 경영학과
    sugang-cli search 2024 자료구조
    sugang-cli rules 재수강 몇 번까지 --year 2024
    sugang-cli check 2024 --taken 자료구조,이산수학 --cert social_service
    sugang-cli plan 2024 --taken-file 내이수.txt --start 3-1
    sugang-cli web | gui | mcp

이수내역은 인자나 파일로만 받고 저장하지 않는다(--saved는 tkinter 앱이 저장한 파일을 읽기만 한다).
결과는 사람이 읽는 글로 내보내고, --json을 주면 MCP 도구와 같은 JSON을 내보낸다.
"""

from __future__ import annotations

import argparse
import codecs
import json
import sys
from pathlib import Path

from . import planner, rules, service
from .data import DEFAULT_DEPT, UserState
from .service import NOTICE, SugangError

_FALLBACK = {"—": "-", "–": "-", "→": "->", "✔": "O", "✘": "X", "…": "...", "Ⅰ": "I", "Ⅱ": "II"}


def _console_fallback(err: UnicodeEncodeError):
    bad = err.object[err.start:err.end]
    return "".join(_FALLBACK.get(ch, "?") for ch in bad), err.end


codecs.register_error("sugang", _console_fallback)


def _g(x: float) -> str:
    return planner.g(x)


def _split(values: list[str] | None) -> list[str]:
    return [x.strip() for v in values or [] for x in v.split(",") if x.strip()]


def _load_taken(a: argparse.Namespace) -> tuple[list[str], float, dict[str, bool]]:
    """--taken / --taken-file / --saved 를 합친다. 파일은 한 줄에 하나, JSON 배열, 또는 {"taken": [...], "cert": {...}} 형식."""
    taken = _split(a.taken)
    extra = a.extra_credits
    cert = {k: True for k in _split(getattr(a, "cert", None))}
    if a.taken_file:
        text = Path(a.taken_file).read_text(encoding="utf-8-sig").strip()
        if text.startswith(("[", "{")):
            raw = json.loads(text)
            if isinstance(raw, dict):
                taken += [str(x) for x in raw.get("taken", [])]
                extra += float(raw.get("extra_credits", 0))
                cert.update({k: bool(v) for k, v in raw.get("cert", {}).items()})
            else:
                taken += [str(x) for x in raw]
        else:
            taken += [ln.strip() for ln in text.splitlines() if ln.strip() and not ln.lstrip().startswith("#")]
    if a.saved:
        st = UserState.load(a.year)
        if not st.path.exists():
            raise SugangError(f"저장된 이수내역이 없습니다: {st.path}")
        taken += sorted(st.taken)
        extra += st.extra_credits
        cert.update(st.cert)
    return taken, extra, cert


# ---------- 하위 명령 ----------

def cmd_depts(a) -> dict:
    r = service.list_departments(a.year)
    if a.json:
        return r
    college = None
    for d in r["departments"]:
        if d["college"] != college:
            college = d["college"]
            print(f"\n[{college}]")
        school = f" ({d['school']})" if d["school"] else ""
        print(f"  {d['name']}{school}  · {', '.join(str(y)[2:] for y in d['years'])}학번")
    print(f"\n{r['count']}개 학과" + (f" ({a.year}학번)" if a.year else ""))


def cmd_req(a) -> dict:
    r = service.get_requirements(a.year, a.dept)
    if a.json:
        return r
    cr = r["credits"]
    print(f"{a.year}학번 {a.dept} — 졸업 {_g(cr['graduation_credits'])}학점")
    print("\n[전공]")
    for k, v in cr.get("major", {}).items():
        print(f"  {k}: {_g(v)}학점")
    print("\n[교양]")
    for k, v in {**cr.get("liberal_arts", {}), **cr.get("선택교양", {})}.items():
        if v:
            print(f"  {k}: {_g(v)}학점")
    ss = r["social_service"]
    love = ss.get("love_sharing_hours", 12)
    print(f"\n[졸업인증제]\n  사회봉사 {ss.get('total_hours', 32)}시간" + (f" (사랑나눔봉사단 {love}시간 포함)" if love else ""))
    d = r["department_requirement"]
    if not d:
        print(f"  학과지정요건: {r['department_requirement_note']}")
    elif not d.get("areas"):
        print("  학과지정요건: 세부 항목 미확인 — 학과 사무실 확인")
    else:
        for n, area in enumerate(d["areas"], 1):
            tail = " · 채우면 다른 영역 면제" if area.get("exempts_others") else ""
            print(f"  {area['name']} ({area.get('required', 1)}개 이상{tail})")
            for i, opt in enumerate(area.get("options", [])):
                print(f"    area{n}.{i}  {opt}")
    if d and d.get("note"):
        print(f"  ※ {d['note']}")
    if d and d.get("source"):
        print(f"  출처: {d['source']}")


def cmd_search(a) -> dict:
    r = service.search_courses(a.year, a.dept, a.query, a.category, a.limit)
    if a.json:
        return r
    for c in r["courses"]:
        where = c.get("section") or (f"{c['grade']}학년 {c.get('semester', '')}학기" if c.get("grade") else "")
        print(f"  {c['code']}  {c['name']}  {_g(c['credits'])}학점  {c['category']}  {where}".rstrip())
    more = f" (앞 {len(r['courses'])}개만)" if r["total"] > len(r["courses"]) else ""
    print(f"{r['total']}과목{more}")


def cmd_rules(a) -> dict | None:
    hits = rules.search(" ".join(a.query), a.year, a.limit)
    if a.json:
        return {"query": " ".join(a.query), "year": a.year,
                "hits": [{**h.article.to_dict(), "score": h.score} for h in hits]}
    for i, h in enumerate(hits, 1):
        r = h.article
        when = f"개정 {r.revised}" if r.revised else f"수집 {r.collected}"
        print(f"[{i}] {r.citation}  ({when})")
        print("    " + r.text.replace("\n", "\n    "))
        print(f"    출처: {r.url}\n")
    if not hits:
        print("맞는 조항을 찾지 못했습니다.")


def cmd_check(a) -> dict:
    taken, extra, cert = _load_taken(a)
    r = service.check_graduation(a.year, taken, a.dept, extra, cert)
    if a.json:
        return r
    print(f"{a.year}학번 {a.dept} · 인식한 과목 {r['matched_courses']}개")
    if r["unknown_courses"]:
        print(f"  못 찾은 과목: {', '.join(r['unknown_courses'])}")
    for g in r["groups"]:
        print(f"\n[{g['group']}]")
        for c in g["checks"]:
            mark = "○" if c["ok"] else "×"  # cp949 콘솔에서도 보이는 기호
            print(f"  {mark} {c['label']}: {_g(c['earned'])} / {_g(c['required'])}" + (f"  ({c['detail']})" if c.get("detail") else ""))
            if c.get("missing"):
                print(f"      남은 과목: {', '.join(c['missing'])}")
            elif c.get("can_fill_with"):
                print(f"      채울 수 있는 과목: {', '.join(c['can_fill_with'])}")
            if c.get("self_check_key") and not c["ok"]:
                print(f"      직접 체크: --cert {c['self_check_key']}")
    print("\n" + ("졸업요건을 모두 채웠어요." if r["all_ok"] else "아직 채울 요건이 있어요."))


def cmd_plan(a) -> dict:
    taken, extra, _ = _load_taken(a)
    r = service.recommend_plan(a.year, taken, a.dept, a.start, a.max_credits, a.focus, extra)
    if a.json:
        return r
    if r["unknown_courses"]:
        print(f"못 찾은 과목: {', '.join(r['unknown_courses'])}\n")
    for s in r["semesters"]:
        print(f"[{s['semester']}] {_g(s['credits'])}학점")
        for c in s["courses"]:
            print(f"  {c['name']} ({c['code']}, {_g(c['credits'])}학점, {c['category']}) — {c['reason']}")
        print()
    if r["unplaced"]:
        print(f"넣을 칸이 없던 과목: {', '.join(r['unplaced'])}")
    if r["elective_credits_still_needed"] > 0:
        print(f"그래도 남는 졸업학점: {_g(r['elective_credits_still_needed'])}학점 (일반선택 등으로 채우기)")


def cmd_web(a) -> None:
    sys.argv = ["sugang-web", "--port", str(a.port)] + (["--host", a.host] if a.host else [])
    from .web import main
    main()


def cmd_gui(a) -> None:
    from .gui import run
    run(a.year)


def cmd_mcp(a) -> None:
    from .mcp_server import main
    main()


# ---------- 인자 ----------

def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(prog="sugang-cli", description="대구가톨릭대 수강계획 도우미 (명령줄)",
                                 epilog=NOTICE)
    sub = ap.add_subparsers(dest="cmd", required=True, metavar="명령")

    def common(p, year_required=True):
        if year_required:
            p.add_argument("year", type=int, help="학번(입학년도), 예: 2024")
        p.add_argument("--dept", "-d", default=DEFAULT_DEPT, help=f"학과·전공 (기본 {DEFAULT_DEPT})")
        p.add_argument("--json", action="store_true", help="JSON으로 출력")

    def taken_opts(p):
        p.add_argument("--taken", "-t", action="append", metavar="과목",
                       help="이수 과목 번호나 이름. 쉼표로 여러 개, 여러 번 써도 됨")
        p.add_argument("--taken-file", "-f", metavar="파일",
                       help='이수 과목 파일 (한 줄에 하나 / JSON 배열 / {"taken": [...], "cert": {...}})')
        p.add_argument("--saved", action="store_true", help="tkinter 앱이 저장한 이수내역(data/user) 읽기")
        p.add_argument("--extra-credits", type=float, default=0, metavar="학점",
                       help="목록에 없는 과목(일반선택 등) 학점")

    p = sub.add_parser("depts", help="지원 학과 목록")
    p.add_argument("--year", type=int, help="이 학번 편람에 있는 학과만")
    p.add_argument("--json", action="store_true", help="JSON으로 출력")
    p.set_defaults(func=cmd_depts)

    p = sub.add_parser("req", help="졸업 학점 기준·졸업인증제 항목")
    common(p)
    p.set_defaults(func=cmd_req)

    p = sub.add_parser("search", help="과목 찾기")
    common(p)
    p.add_argument("query", nargs="?", default="", help="과목명·번호·교양 영역 일부")
    p.add_argument("--category", "-c", default="", choices=["", "전공필수", "전공선택", "크로스리스팅", "교직", "교양"])
    p.add_argument("--limit", "-n", type=int, default=30)
    p.set_defaults(func=cmd_search)

    p = sub.add_parser("rules", help="학사 규정 찾기 (학칙·학사안내·운영기준)")
    p.add_argument("query", nargs="+", help="질문이나 검색어")
    p.add_argument("--year", type=int, help="입학년도. 주면 그 학번에 적용되는 조항만")
    p.add_argument("--limit", type=int, default=3)
    p.add_argument("--json", action="store_true", help="JSON으로 출력")
    p.set_defaults(func=cmd_rules)

    p = sub.add_parser("check", help="졸업요건 판정")
    common(p)
    taken_opts(p)
    p.add_argument("--cert", action="append", metavar="키",
                   help="졸업인증 체크 키 (social_service, area1.0 … req 명령에서 확인). 쉼표로 여러 개")
    p.set_defaults(func=cmd_check)

    p = sub.add_parser("plan", help="졸업까지 추천 수강계획")
    common(p)
    taken_opts(p)
    p.add_argument("--start", "-s", default="1-1", choices=planner.SLOTS, help="시작 학기 칸 (예: 3-1)")
    p.add_argument("--max-credits", type=float, default=planner.MAX_CREDITS, help="학기당 최대 학점")
    p.add_argument("--focus", default="balanced", choices=["balanced", "major"],
                   help="balanced: 전공·교양 고르게 / major: 전공선택 먼저")
    p.set_defaults(func=cmd_plan)

    p = sub.add_parser("web", help="웹 앱 서버 실행")
    p.add_argument("--port", type=int, default=8000)
    p.add_argument("--host", default="")
    p.set_defaults(func=cmd_web)

    p = sub.add_parser("gui", help="tkinter 앱 실행")
    p.add_argument("--year", type=int)
    p.set_defaults(func=cmd_gui)

    p = sub.add_parser("mcp", help="MCP 서버(stdio) 실행")
    p.set_defaults(func=cmd_mcp)
    return ap


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(errors="sugang")  # cp949 콘솔에서 못 쓰는 기호는 비슷한 글자로
        except (AttributeError, LookupError):
            pass
    a = build_parser().parse_args(argv)
    try:
        out = a.func(a)
    except (SugangError, OSError, json.JSONDecodeError) as e:
        print(f"오류: {e}", file=sys.stderr)
        return 2
    if out is not None:
        print(json.dumps(out, ensure_ascii=False, indent=2))
    elif a.cmd in ("req", "check", "plan"):
        print(f"\n※ {NOTICE}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

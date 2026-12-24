"""남은 학기 수강계획: 학기 칸(1-1 ~ 4-2)에 아직 채우지 못한 요건 과목을 배치한다."""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from .checker import BALANCE_OTHER, balance_unit, evaluate
from .data import Catalog, Course, UserState

SLOTS = [f"{y}-{s}" for y in range(1, 5) for s in (1, 2)]
MAX_CREDITS = 18  # 한 학기 기본 최대 신청학점 (학칙상 성적 우수자는 더 신청 가능)


def offered(c: Course, sem: int) -> bool:
    """과목이 1학기(sem=1) 또는 2학기(sem=2)에 개설되는지. 정보가 없으면 개설된다고 본다."""
    text = c.semester.replace(" ", "")
    if c.is_major:
        terms = {t for t in text.split(",") if t}
        return not terms or str(sem) in terms
    first = "1" in text or "봄" in text  # 학번에 따라 "1학기", "1", "1,2", "1.2", "봄,가을학기"로 적혀 있다
    second = "2" in text or "가을" in text
    if not (first or second):
        return True
    return first if sem == 1 else second


def base_name(c: Course) -> str:
    """수준별 분반(초급/중급/고급)과 공백을 뗀 과목 이름. 같은 과목을 두 번 고르지 않는 데 쓴다."""
    return re.sub(r"(초급|중급|고급)$", "", "".join(c.name.split()))


def language(c: Course) -> str:
    """외국어 과목의 언어 (예: 실용영어, 실용중국어). 외국어 과목이 아니면 빈 문자열."""
    m = re.match(r"(실용\S+?어)", c.name.replace(" ", ""))
    return m.group(1) if m and "외국어" in c.section else ""


_NUMERAL = {"Ⅰ": 1, "Ⅱ": 2, "Ⅲ": 3, "Ⅳ": 4, "I": 1, "II": 2, "III": 3, "IV": 4, "1": 1, "2": 2, "3": 3, "4": 4}
_SERIES = re.compile(r"^(.+?)(?<![0-9A-Za-z])\(?(Ⅰ|Ⅱ|Ⅲ|Ⅳ|III|II|IV|I|[1-4])\)?(\(.*\))?$")


def series(c: Course) -> tuple[tuple, int] | None:
    """이어서 듣는 과목이면 (묶음, 순번). 예: 실용영어 II(회화)초급 → (실용영어·(회화), 2). 아니면 None."""
    m = _SERIES.match(base_name(c))
    return ((m[1], m[3] or "", c.is_major), _NUMERAL[m[2]]) if m else None


def _in_series_order(courses: list[Course]) -> list[Course]:
    """이어 듣는 과목끼리만 번호 순서로 바꾼다. 다른 과목의 차례는 그대로 둔다."""
    out = list(courses)
    where: dict[tuple, list[int]] = {}
    for i, c in enumerate(courses):
        if x := series(c):
            where.setdefault(x[0], []).append(i)
    for spots in where.values():
        for i, c in zip(spots, sorted((courses[i] for i in spots), key=lambda c: series(c)[1])):
            out[i] = c
    return out


def _series_bounds(c: Course, plan: dict[str, list[str]], by_code: dict[str, Course]) -> tuple[int, int]:
    """계획에 있는 앞 번호 과목의 마지막 칸과 뒤 번호 과목의 첫 칸. 없으면 -1과 len(SLOTS)."""
    lo, hi = -1, len(SLOTS)
    if me := series(c):
        for i, s in enumerate(SLOTS):
            for code in plan[s]:
                other = series(by_code[code])
                if other and other[0] == me[0]:
                    if other[1] < me[1]:
                        lo = max(lo, i)
                    elif other[1] > me[1]:
                        hi = min(hi, i)
    return lo, hi


def recommended_slot(c: Course) -> int:
    """전공 과목의 권장 학년·학기 칸 번호(0~7). 교양은 0, 'Ⅱ'가 붙은 교양(Ⅰ 다음 과목)은 1."""
    if not c.is_major:
        return 1 if re.search(r"(Ⅱ|\bII\b)", c.name) else 0
    if not c.year.isdigit():
        return 0
    first_sem = int(c.semester.split(",")[0]) if c.semester[:1].isdigit() else 1
    return (int(c.year) - 1) * 2 + (first_sem - 1)


@dataclass
class Suggestion:
    plan: dict[str, list[str]]                            # 칸 → 과목 코드 (기존 계획 포함)
    added: list[str] = field(default_factory=list)        # 이번에 새로 넣은 과목
    unplaced: list[str] = field(default_factory=list)     # 넣을 칸이 없던 과목
    elective_needed: float = 0.0                          # 그래도 남는 졸업학점 (일반선택 등)
    reasons: dict[str, str] = field(default_factory=dict)  # 과목 코드 → 이 칸에 넣은 이유


def planned_state(state: UserState, plan: dict[str, list[str]]) -> UserState:
    codes = {c for codes in plan.values() for c in codes}
    return UserState(state.year, state.taken | codes, state.extra_credits, dict(state.cert))


def suggest(cat: Catalog, state: UserState, plan: dict[str, list[str]] | None = None,
            start: str = "1-1", max_credits: float = MAX_CREDITS) -> Suggestion:
    """기존 계획은 그대로 두고, 남은 요건을 채울 과목을 start 칸부터 배치한다.

    순서: 전공필수 → 교양필수 부족분 → 전공학점 부족분(전공선택, 권장 학년 순).
    """
    by_code = cat.by_code()
    plan = {s: [c for c in plan.get(s, []) if c in by_code] for s in SLOTS} if plan else {s: [] for s in SLOTS}
    first = SLOTS.index(start) if start in SLOTS else 0
    report = evaluate(cat, planned_state(state, plan))
    checks = {c.label: c for g in report.groups.values() for c in g}

    queue: list[Course] = []
    picked: set[str] = set()
    names = {base_name(by_code[c]) for c in planned_state(state, plan).taken if c in by_code}

    reasons: dict[str, str] = {}

    def take(code: str, why: str = "") -> Course:
        reasons[code] = why
        picked.add(code)
        names.add(base_name(by_code[code]))
        queue.append(by_code[code])
        return by_code[code]

    for code in checks["전공필수 과목"].candidates:
        take(code, "전공필수 · 꼭 들어야 하는 과목")
    for c in report.groups["교양필수"]:
        short = c.required - c.earned
        cands = c.candidates
        if "외국어" in c.label:
            # 외국어는 '동일 외국어'로 채워야 한다: 이미 들은 언어, 없으면 영어 하나로
            done = [language(by_code[k]) for k in planned_state(state, plan).taken if k in by_code]
            lang = next((l for l in done if l), "실용영어")
            same = [k for k in cands if language(by_code[k]) == lang]
            cands = same or cands
        units: set[str] = set()  # 타계열 균형교양은 서로 다른 계열(영역)에서 골라야 한다
        # 두 학기 모두 열리는 과목을 먼저
        for code in sorted(cands, key=lambda k: not (offered(by_code[k], 1) and offered(by_code[k], 2))):
            if short <= 0:
                break
            unit = balance_unit(cat, by_code[code]) if c.label == BALANCE_OTHER else ""
            if code not in picked and base_name(by_code[code]) not in names and unit not in units:
                if unit:
                    units.add(unit)
                short -= take(code, f"교양필수 '{c.label}' 채우기").credits
    major = checks["전공 학점 (단수전공)"]
    short = major.required - major.earned - sum(c.credits for c in queue if c.category == "전공필수")
    electives = [by_code[k] for k in major.candidates if by_code[k].category == "전공선택" and k not in picked]
    for c in sorted(electives, key=recommended_slot):
        if short <= 0:
            break
        short -= take(c.code, f"전공 학점({g(major.required)}학점) 채우기").credits

    load = {s: sum(by_code[c].credits for c in plan[s]) for s in SLOTS}
    added, unplaced = [], []
    for c in _in_series_order(sorted(queue, key=recommended_slot)):
        order = list(range(max(first, recommended_slot(c)), len(SLOTS))) + list(range(first, len(SLOTS)))
        spots = [i for i in order if offered(c, i % 2 + 1) and load[SLOTS[i]] + c.credits <= max_credits]
        # Ⅰ은 Ⅱ보다 앞 학기에. 자리가 없으면 같은 학기까지 허용하고, Ⅱ를 Ⅰ보다 먼저 넣지는 않는다.
        # 학생이 직접 넣은 Ⅱ가 이미 앞에 있으면 그대로 두고 Ⅰ을 넣을 수 있는 칸에 넣는다.
        lo, hi = _series_bounds(c, plan, by_code)
        i = next((i for i in spots if lo < i < hi), None)
        if i is None:
            i = next((i for i in spots if lo <= i <= hi), next((i for i in spots if lo <= i), None))
        if i is None:
            unplaced.append(c.code)
            continue
        plan[SLOTS[i]].append(c.code)
        load[SLOTS[i]] += c.credits
        added.append(c.code)

    total = evaluate(cat, planned_state(state, plan)).groups["총 이수학점"][0]
    return Suggestion(plan, added, unplaced, max(0.0, total.required - total.earned),
                      {k: reasons[k] for k in added})


def g(x: float) -> str:
    return f"{x:g}"


def slot_label(i: int) -> str:
    return f"{i // 2 + 1}학년 {i % 2 + 1}학기"


FILL_FOCUS = ("balanced", "major")


def _general_fill_order(c: Course) -> tuple:
    """졸업학점을 채울 교양선택 예시 순서: 전공과 가까운 영역 → 진로 → 나머지. 두 학기 모두 열리는 과목 먼저."""
    sec = c.section.replace(" ", "")
    near = 0 if any(k in sec for k in ("자연공학", "학문기초", "과학과기술", "자연과수리")) else \
        1 if "진로" in sec else 2
    return (near, not (offered(c, 1) and offered(c, 2)), "사이버" in c.area, c.code)


def recommend(cat: Catalog, state: UserState, plan: dict[str, list[str]] | None = None,
              start: str = "1-1", max_credits: float = MAX_CREDITS, focus: str = "balanced") -> Suggestion:
    """졸업까지의 추천 플랜: suggest()로 요건 과목을 넣고, 남는 졸업학점을 학기별로 고르게 채운다.

    - 기존 계획은 그대로 둔다.
    - 남는 학점은 전공선택(권장 학년 순)과 교양선택 예시로 채운다.
      focus="balanced"면 둘을 번갈아, "major"면 전공선택을 먼저 쓴다.
    - 한 칸에는 남은 학기에 고르게 나눈 목표 학점까지 먼저 채우고, 넘치면 최대 학점까지 쓴다.
    """
    base = suggest(cat, state, plan, start, max_credits)
    by_code = cat.by_code()
    plan, reasons = base.plan, dict(base.reasons)
    first = SLOTS.index(start) if start in SLOTS else 0
    gap = base.elective_needed
    if gap > 0:
        st = planned_state(state, plan)
        names = {base_name(by_code[c]) for c in st.taken if c in by_code}
        # 전공선택 다음에 크로스리스팅(다른 학과 개설, 21학점까지 전공 인정)
        majors = sorted((c for c in cat.majors if c.category in ("전공선택", "크로스리스팅") and c.code not in st.taken),
                        key=lambda c: (c.category != "전공선택", recommended_slot(c)))
        # 교양은 졸업학점의 42%를 넘기지 않는다(2019~2021학번 교양 상한, 이후 폐지됐지만 안전하게)
        grad = cat.credits.get("graduation_credits", 0) or 0
        la_room = grad * 0.42 - sum(by_code[c].credits for c in st.taken if c in by_code and not by_code[c].is_major)
        generals = sorted((c for c in cat.generals if c.code not in st.taken
                           and not c.section.startswith(("기초교양", "건학", "목적형"))),
                          key=_general_fill_order)
        if focus == "major":
            order = majors + generals
        else:
            order = [x for pair in zip(majors, generals) for x in pair]
            order += majors[len(generals):] + generals[len(majors):]
        load = {s: sum(by_code[c].credits for c in plan[s] if c in by_code) for s in SLOTS}
        left = SLOTS[first:]
        target = (sum(load[s] for s in left) + gap) / max(1, len(left))
        # Ⅱ만 따로 권하지 않는다: Ⅰ을 들었거나 계획에 있을 때만 넣고, 아니면 Ⅰ을 다 살펴본 뒤 다시 본다
        numbers = {series(c) for c in cat.majors + cat.generals} - {None}
        have = {series(by_code[c]) for c in st.taken if c in by_code} - {None}

        def waits(c: Course) -> bool:
            x = series(c)
            return bool(x) and (x[0], x[1] - 1) in numbers and (x[0], x[1] - 1) not in have

        order = order + [c for c in order if waits(c)]
        for c in order:
            if gap <= 0:
                break
            key = base_name(c)
            if waits(c):
                continue
            if key in names or (not c.is_major and c.credits > la_room):
                continue
            after, before = _series_bounds(c, plan, by_code)
            spots = [i for i in range(max(first, recommended_slot(c)), len(SLOTS)) if offered(c, i % 2 + 1)
                     and load[SLOTS[i]] + c.credits <= max_credits and after <= i <= before]
            spots = [i for i in spots if after < i < before] or spots
            if not spots:
                continue
            i = next((i for i in spots if load[SLOTS[i]] + c.credits <= target + 1), None)
            if i is None:
                i = min(spots, key=lambda i: load[SLOTS[i]])
            plan[SLOTS[i]].append(c.code)
            load[SLOTS[i]] += c.credits
            names.add(key)
            have.add(series(c))
            gap -= c.credits
            if not c.is_major:
                la_room -= c.credits
            base.added.append(c.code)
            reasons[c.code] = (f"졸업 학점 채우기 · {c.category} (교육과정 권장 {c.year}학년)" if c.is_major
                               else f"졸업 학점 채우기 · 교양선택 예시 ({c.section.split('-')[-1]}) — 원하는 교양으로 바꿔도 돼요")
    for s in SLOTS:
        for code in plan[s]:
            c = by_code.get(code)
            if code in reasons and c and c.is_major and recommended_slot(c) < SLOTS.index(s) \
                    and recommended_slot(c) >= first and "늦게" not in reasons[code]:
                reasons[code] += f" · 권장 {slot_label(recommended_slot(c))}보다 늦게 배치(학기 학점 한도)"
    total = evaluate(cat, planned_state(state, plan)).groups["총 이수학점"][0]
    return Suggestion(plan, base.added, base.unplaced, max(0.0, total.required - total.earned),
                      {k: reasons[k] for k in base.added if k in reasons})

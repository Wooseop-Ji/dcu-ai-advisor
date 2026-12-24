"""졸업요건 충족 여부를 계산한다."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable

from .data import Catalog, Course, UserState
from .transitions import SELECTED, nospace as _nospace

CROSS_LISTING_LIMIT = 21  # 크로스리스팅 과목은 재학 중 21학점까지 전공 인정


@dataclass
class Check:
    label: str
    earned: float
    required: float
    detail: str = ""
    missing: list[str] = field(default_factory=list)
    candidates: list[str] = field(default_factory=list)  # 이 요건을 채울 수 있는 미이수 과목 코드
    self_key: str = ""  # 과목 목록으로 판정할 수 없어 학생이 직접 체크하는 요건이면 state.cert 의 키

    @property
    def ok(self) -> bool:
        return self.earned >= self.required and not self.missing


@dataclass
class Report:
    groups: dict[str, list[Check]]

    @property
    def ok(self) -> bool:
        return all(c.ok for checks in self.groups.values() for c in checks)


SCIENCE_CODING = ("R프로그래밍기초", "C프로그래밍기초", "파이썬프로그래밍기초", "AI활용앱프로그래밍")


def designated_aisw(cat: Catalog, leaf: str) -> tuple[str, ...]:
    """AI·SW 영역 중 들을 과목이 정해진 칸의 과목 이름(공백 없음). 정해져 있지 않으면 빈 튜플.

    편람 '교양교육과정 영역별 이수기준': 2024학번까지의 계열필수는 자연공학계열 과목으로,
    2025학번부터의 실생활과코딩은 자연공학계열 과목(사범대학은 AI시대의디지털교육)으로 듣는다.
    """
    if leaf == "실생활과코딩" and cat.college == "사범대학":
        return ("AI시대의디지털교육",)
    if leaf == "실생활과코딩" or (leaf == "계열" and _nospace(cat.credits.get("field", "")) == "자연공학"):
        return SCIENCE_CODING
    return ()


BALANCE_FIELD = {  # 균형교양 영역 → 계열. 2021학번까지와 2022학번부터의 영역 이름이 다르다
    "인간과문학": "인문사회", "역사와철학": "인문사회", "사회와세계": "인문사회",
    "문학과철학": "인문사회", "사회와역사": "인문사회",
    "예술과문화": "예체능",
    "자연과수리": "자연공학", "과학과기술": "자연공학",
}
BALANCE_OTHER = "균형교양/타계열"


def balance_unit(cat: Catalog, c: Course) -> str:
    """타계열 균형교양에서 서로 달라야 하는 단위. 단위마다 2학점까지만 인정한다.

    2020~2021학번은 '타 계열 2개영역 4학점'이라 영역, 2022학번부터는 '나머지 2개 계열 각각 2학점'이라 계열이다.
    """
    area = _nospace(c.section).removeprefix("균형교양-")
    return area if cat.year <= 2021 else BALANCE_FIELD.get(area, "")


def _balance_match(cat: Catalog, own: bool) -> Callable[[Course], bool]:
    mine = _nospace(cat.credits.get("field", ""))

    def match(c: Course) -> bool:
        area = _nospace(c.section)
        if not area.startswith("균형교양-"):
            return False
        same = BALANCE_FIELD.get(area.removeprefix("균형교양-")) == mine
        if not own:
            return not same
        # 2022학번부터 소속계열은 '○○의이해와탐구' 과목으로 채워야 한다
        return same and (cat.year <= 2021 or "이해와탐구" in _nospace(c.name))
    return match


def _liberal_arts_rules(cat: Catalog) -> list[tuple[str, float, Callable[[Course], bool]]]:
    """requirements/<연도>/<학과>.toml 의 [liberal_arts] 키를 교양 과목 매칭 규칙으로 바꾼다.

    - 건학이념및인성/* : 하위 칸을 합쳐 영역 전체로 본다(과목 목록에 건학·인성 구분이 없다)
    - 균형교양/소속계열, 균형교양/타계열 : 과목의 영역을 계열로 바꿔 학과 계열과 비교한다
    - 기초교양/X : 영역 이름이 '기초교양-X' 인 과목
    - 기초교양/AISW/Y (2020~2021학번은 기초교양/소프트웨어/Y) : AI·SW 영역에서 과목영역에 Y가 들어간 과목.
      Y에 맞는 과목이 하나도 없으면 AI·SW 영역 전체로 합친다.
    """
    merged: dict[str, list] = {}

    def add(label: str, credits: float, match: Callable[[Course], bool]) -> None:
        if label in merged:
            merged[label][0] += credits
        else:
            merged[label] = [credits, match]

    is_aisw = lambda c: "AI·SW" in c.section or c.section.endswith("소프트웨어")
    for key, credits in cat.credits.get("liberal_arts", {}).items():
        if not credits:  # 0학점 칸(예: 교사와인성교육 — 교직 이수자만 해당)은 요건이 아니다
            continue
        parts = key.split("/")
        group = parts[0]
        if group == "건학이념및인성":
            add(group, credits, lambda c: _nospace(c.section).startswith("건학이념"))
        elif group == "균형교양":
            add(key, credits, _balance_match(cat, own=parts[-1] == "소속계열"))
        elif len(parts) >= 3 and parts[1].replace("·", "") in ("AISW", "소프트웨어"):
            # 2022학번부터 'AI·SW', 2020~2021학번은 '소프트웨어'라는 이름의 같은 영역
            area, leaf = parts[1], parts[2]
            names = designated_aisw(cat, leaf)
            match = lambda c, y=leaf, n=names: is_aisw(c) and (_nospace(c.name) in n if n else y in _nospace(c.area))
            if any(match(c) for c in cat.generals):
                add(f"{area}/{leaf}", credits, match)
            else:
                add(area, credits, is_aisw)
        else:
            sub = parts[-1]
            add(sub, credits, lambda c, s=sub: _nospace(c.section) == f"기초교양-{s}")
    return [(label, v[0], v[1]) for label, v in merged.items()]


def _untaken(courses: list[Course], taken: list[Course]) -> list[str]:
    """아직 듣지 않은 과목 코드. 같은 이름의 과목은 한 번만(다른 과목번호로 개설된 같은 과목)."""
    seen = {_nospace(c.name) for c in taken}
    out = []
    for c in courses:
        key = _nospace(c.name)
        if key not in seen:
            seen.add(key)
            out.append(c.code)
    return out


def _liberal_arts_check(cat: Catalog, label: str, need: float, pool: list[Course], got: list[Course],
                        taken: list[Course]) -> Check:
    """교양필수 한 영역을 판정한다. pool: 이 영역의 모든 과목, got: 그중 들은 과목."""
    t = cat.transition
    detail = ", ".join(c.name for c in got)
    if label.endswith("/계열") and t.waives_field_aisw:
        note = "이수하지 않아도 됨 (2024학번 이전 경과조치)"
        return Check(label, sum(c.credits for c in got), 0, detail=f"{detail} · {note}" if detail else note)

    # 예전 과목과 그것을 대신하는 새 과목은 같은 과목이므로 한 번만 센다
    credits: dict[str, float] = {}
    for c in got:
        name = t.canonical(c.name)
        credits[name if name in t.replaced.values() else c.code] = c.credits
    earned = sum(credits.values())
    left = [c for c in pool if _nospace(c.name) not in t.replaced and t.canonical(c.name) not in credits]
    if label.endswith(f"/{SELECTED}") and t.selected:
        left = [c for c in left if _nospace(c.name) == t.selected]
    names = designated_aisw(cat, label.rsplit("/", 1)[-1])
    if names and earned < need:
        detail = f"{', '.join(names)} 중 1과목" if len(names) > 1 else names[0]
    if label == BALANCE_OTHER:
        units: dict[str, float] = {}
        for c in got:
            unit = balance_unit(cat, c)
            units[unit] = units.get(unit, 0) + c.credits
        earned = sum(min(v, 2) for v in units.values())
        left = [c for c in left if units.get(balance_unit(cat, c), 0) < 2]
        kind = "영역 2개에서" if cat.year <= 2021 else "계열 2개에서"
        detail = f"서로 다른 {kind} 2학점씩" + (f" · {detail}" if detail else "")
    return Check(label, earned, need, detail=detail, candidates=_untaken(left, taken))


def evaluate(cat: Catalog, state: UserState) -> Report:
    by_code = cat.by_code()
    taken = [by_code[c] for c in state.taken if c in by_code]

    # 전공
    major = sum(c.credits for c in taken if c.category in ("전공필수", "전공선택"))
    cross = sum(c.credits for c in taken if c.category == "크로스리스팅")
    major_total = major + min(cross, CROSS_LISTING_LIMIT)
    required_major = [c for c in cat.majors if c.category == "전공필수"]
    waived = [c for c in required_major
              if _nospace(c.name) == cat.transition.waived_major and c.code not in state.taken]
    required_major = [c for c in required_major if c not in waived]
    missing_required = [f"{c.year}-{c.semester} {c.name}" for c in required_major
                        if c.code not in state.taken]
    major_need = cat.credits.get("major", {}).get("단수", 0)
    major_checks = [
        Check("전공 학점 (단수전공)", major_total, major_need,
              detail=f"전공 {major:g} + 크로스리스팅 {min(cross, CROSS_LISTING_LIMIT):g}"
                     + (f" (초과 {cross - CROSS_LISTING_LIMIT:g}학점은 일반선택)" if cross > CROSS_LISTING_LIMIT else ""),
              candidates=_untaken([c for c in cat.majors if c.category in ("전공필수", "전공선택")
                                   and c not in waived], taken)),
        Check("전공필수 과목", len(required_major) - len(missing_required), len(required_major),
              detail="모두 이수해야 함" + "".join(f" · {c.name}는 이수하지 않아도 됨" for c in waived), missing=missing_required,
              candidates=[c.code for c in required_major if c.code not in state.taken]),
    ]

    # 교양필수
    la_checks = []
    for label, need, match in _liberal_arts_rules(cat):
        if not any(match(c) for c in cat.generals):
            # 편람 교양 과목표에 과목이 없는 요건(예: 2020~2021 사범대 '교사와 인성교육')은 직접 체크
            key = f"la.{label}"
            la_checks.append(Check(label, need if state.cert.get(key) else 0, need,
                                   detail="과목 목록에 없어 직접 체크 · e-Advisor에서 확인", self_key=key))
            continue
        got = [c for c in taken if c.category == "교양" and match(c)]
        la_checks.append(_liberal_arts_check(cat, label, need, [c for c in cat.generals if match(c)], got, taken))

    # 총 학점
    total = sum(c.credits for c in taken) + state.extra_credits
    total_checks = [Check("졸업 학점", total, cat.credits.get("graduation_credits", 0),
                          detail=f"체크한 과목 {total - state.extra_credits:g} + 기타 {state.extra_credits:g}")]

    # 졸업인증제 (사용자가 직접 체크)
    cert = cat.certification
    ss = cert.get("social_service", {})
    cert_checks = [Check(
        f"사회봉사 {ss.get('total_hours', 32)}시간"
        + (f" (사랑나눔 {ss.get('love_sharing_hours', 12)}시간 포함)" if ss.get("love_sharing_hours", 12) else ""),
        float(state.cert.get("social_service", False)), 1)]
    for c in department_checks(cat, state):
        cert_checks.append(c)

    return Report({
        "총 이수학점": total_checks,
        "전공": major_checks,
        "교양필수": la_checks,
        "졸업인증제": cert_checks,
    })


def department_checks(cat: Catalog, state: UserState) -> list[Check]:
    """졸업인증제 학과지정요건. certification.toml 의 [department."<학과>"] 기준.

    - 학과 항목이 없으면 학과지정요건 없는 학과(학사공지 <표2>에 없음) → 요건 없음
    - 적용 학번 전 입학생 → 요건 없음
    - areas(영역별 인정 항목)가 있으면 영역마다 "몇 개 이상" 체크, 없으면 한 칸 직접 체크
    """
    dept = cat.certification.get("department", {})
    if not dept or cat.year < dept.get("applies_from_year", 0):
        return []
    areas = dept.get("areas", [])
    if not areas:
        return [Check("학과지정요건", float(state.cert.get("department", False)), 1,
                      detail="세부 항목은 학과 사무실·e-Advisor에서 확인")]
    got = [sum(1 for i in range(len(a.get("options", []))) if state.cert.get(f"area{n}.{i}"))
           for n, a in enumerate(areas, 1)]
    need = [a.get("required", 1) for a in areas]
    done = [g >= r for g, r in zip(got, need)]
    # exempts_others: 이 영역을 채우면 나머지 영역이 면제된다(예: 전기공학과 기타영역).
    # 반대로 나머지를 모두 채우면 이 영역은 채우지 않아도 된다.
    waiver = [bool(a.get("exempts_others")) for a in areas]
    waived = any(d and w for d, w in zip(done, waiver))
    regular = [d for d, w in zip(done, waiver) if not w]
    regular_done = bool(regular) and all(regular)  # 모든 영역이 '택1'이면 하나는 채워야 한다
    out = []
    for n, a in enumerate(areas):
        ok = done[n] or waived or (waiver[n] and regular_done)
        detail = "" if done[n] or not ok else "다른 영역 충족으로 면제"
        out.append(Check(a.get("name", f"학과영역 {n + 1}"), need[n] if ok else got[n], need[n], detail=detail))
    return out

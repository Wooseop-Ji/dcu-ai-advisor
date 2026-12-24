"""이전 학번 경과조치와 균형교양 계열 판정 (근거: src/sugang/transitions.py 머리말, 편람 '교양교육과정 영역별 이수기준')."""

import pytest

from sugang import planner, service
from sugang.checker import balance_unit, evaluate
from sugang.data import UserState, departments, load_catalog

CS, BIZ = "컴퓨터공학전공", "경영학과"


def judge(year, dept, *names):
    r = service.check_graduation(year, list(names), dept)
    assert not r["unknown_courses"]
    return {c["label"]: c for g in r["groups"] for c in g["checks"]}


def fills(check):
    return {"".join(x.split("(")[0].split()) for x in check.get("can_fill_with", [])}


@pytest.mark.parametrize("year,dept,waived", [
    (2022, BIZ, True), (2024, "시각디자인과", True), (2023, "간호학과", True),
    (2024, CS, False), (2024, "물리치료학과", False)])
def test_field_aisw_waived_only_for_some(year, dept, waived):
    c = judge(year, dept)["AI·SW/계열"]
    assert (c["required"] == 0 and c["ok"]) if waived else (c["required"] == 2 and not c["ok"])


@pytest.mark.parametrize("dept,name", [(CS, "AI활용창의적문제해결"), ("영어교육과", "AI시대의디지털교육")])
def test_selected_aisw_uses_new_course(dept, name):
    assert fills(judge(2024, dept)["AI·SW/학과선정"]) == {name}


def test_old_selected_course_still_counts():
    assert judge(2024, CS, "알기쉬운코딩")["AI·SW/학과선정"]["ok"]


def test_ethics_course_waived_when_not_taken():
    c = judge(2020, "심리학과")["전공필수 과목"]
    assert c["required"] == 1 and not any("직업윤리" in m for m in c["missing"])
    done = judge(2020, "심리학과", "대가길라잡이", "진로와취업을위한전공별직업윤리")
    assert done["전공필수 과목"]["earned"] == done["전공필수 과목"]["required"] == 2
    assert done["전공 학점 (단수전공)"]["earned"] == 2


def test_replaced_courses_count_once():
    label = "건학이념및인성"
    assert fills(judge(2024, CS)[label]) == {"참삶의길Ⅰ", "참삶의길Ⅱ", "인성캠프"}
    assert fills(judge(2024, CS, "가톨릭사상")[label]) == {"참삶의길Ⅱ", "인성캠프"}
    assert judge(2024, CS, "가톨릭사상", "참삶의길 Ⅱ", "인성캠프")[label]["ok"]
    # 가톨릭사상과 참삶의길 Ⅰ은 같은 자리라 둘 다 들어도 한 번만 센다
    twice = judge(2024, CS, "가톨릭사상", "참삶의길 Ⅰ", "인성캠프")[label]
    assert twice["earned"] == 3 and not twice["ok"]


@pytest.mark.parametrize("year,label", [(2024, "AI·SW/공통"), (2025, "AI·SW/문제해결과컴퓨팅적사고")])
def test_computational_thinking_replaced(year, label):
    assert fills(judge(year, CS)[label]) == {"인공지능시대의컴퓨팅적사고"}
    assert judge(year, CS, "인공지능시대의컴퓨팅적사고")[label]["ok"]
    assert judge(year, CS, "문제해결과컴퓨팅적사고")[label]["ok"]


def test_colleges_with_own_rules_are_untouched():
    assert fills(judge(2024, "상담심리학과")["건학이념및인성"]) == {"가톨릭사상", "참삶의길", "인성캠프"}


def test_balance_needs_every_field_from_2022():
    own, other = "균형교양/소속계열", "균형교양/타계열"
    same_field = judge(2022, BIZ, "문예사조", "문학과정치", "단테와 저승여행")
    assert not same_field[own]["ok"] and same_field[other]["earned"] == 0
    two_arts = judge(2022, BIZ, "예술의이해와탐구", "르네상스예술과문화")
    assert two_arts[other]["earned"] == 2
    good = judge(2022, BIZ, "사회과학의이해와탐구", "예술의이해와탐구", "수리과학의이해와탐구")
    assert good[own]["ok"] and good[other]["ok"]


def test_balance_uses_areas_until_2021():
    """2020~2021학번은 타 계열의 서로 다른 '영역' 2개면 되고, 소속계열 과목은 정해져 있지 않다."""
    cat = load_catalog(2021, CS)
    pick = lambda area: [c.code for c in cat.generals if c.section == f"균형교양-{area}"]
    def other(*codes):
        r = evaluate(cat, UserState(2021, set(codes)))
        return {c.label: c for c in r.groups["교양필수"]}
    humanities, society, nature = pick("인간과문학"), pick("사회와세계"), pick("과학과기술")
    assert other(humanities[0], society[0])["균형교양/타계열"].ok
    assert other(humanities[0], humanities[1])["균형교양/타계열"].earned == 2
    assert other(nature[0])["균형교양/소속계열"].ok


def test_split_cell_rows_keep_first_value():
    for year, dept in ((2020, "사회학과"), (2021, "수학교육과"), (2021, "역사교육과")):
        assert judge(year, dept)["균형교양/타계열"]["required"] == 4


@pytest.mark.parametrize("year", range(2020, 2027))
def test_plan_fills_liberal_arts_with_new_rules(year):
    """처음부터 짠 계획이 교양필수를 모두 채우고, 더는 듣지 않는 예전 과목을 넣지 않는다."""
    for dept, info in departments().items():
        if year not in info["years"]:
            continue
        cat = load_catalog(year, dept)
        s = planner.suggest(cat, UserState(year), max_credits=24)
        names = {cat.by_code()[c].name.replace(" ", "") for c in s.added}
        assert not names & (set(cat.transition.replaced) | {cat.transition.waived_major} - {""}), dept
        r = evaluate(cat, planner.planned_state(UserState(year), s.plan))
        assert not [c.label for c in r.groups["교양필수"] if not c.ok and not c.self_key], dept


SCIENCE = {"R프로그래밍기초", "C프로그래밍기초", "파이썬프로그래밍기초", "AI활용앱프로그래밍"}


@pytest.mark.parametrize("year", range(2020, 2027))
def test_science_field_needs_designated_coding_course(year):
    label = {2020: "소프트웨어/계열", 2021: "소프트웨어/계열"}.get(year, "AI·SW/계열" if year <= 2024 else "AI·SW/실생활과코딩")
    assert fills(judge(year, CS)[label]) == SCIENCE
    assert judge(year, CS, "AI 활용앱프로그래밍")[label]["ok"]
    if year <= 2024:  # 다른 계열 과목은 졸업학점에만 들어간다
        r = judge(year, CS, "코딩:생각을 현실로")
        assert r[label]["earned"] == 0 and r["졸업 학점"]["earned"] == 2


@pytest.mark.parametrize("year", [2025, 2026])
@pytest.mark.parametrize("dept", ["영어교육과", "수학교육과", "체육교육과"])
def test_education_college_needs_digital_education(year, dept):
    label = "AI·SW/실생활과코딩"
    assert fills(judge(year, dept)[label]) == {"AI시대의디지털교육"}
    assert judge(year, dept, "AI 시대의디지털교육")[label]["ok"]
    assert not judge(year, dept, "파이썬프로그래밍기초")[label]["ok"]

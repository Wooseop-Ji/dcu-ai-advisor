"""이어 듣는 과목(Ⅰ → Ⅱ)의 순서와 교양 개설 학기 읽기."""

from dataclasses import replace

import pytest

from sugang import planner
from sugang.data import UserState, departments, load_catalog
from sugang.planner import SLOTS, offered, series


def slots_by_series(cat, plan):
    by, out = cat.by_code(), {}
    for i, s in enumerate(SLOTS):
        for code in plan[s]:
            if x := series(by[code]):
                out.setdefault(x[0], []).append((i, x[1]))
    return out


def out_of_order(cat, plan):
    return [key for key, xs in slots_by_series(cat, plan).items()
            if any(i > j and n < m for i, n in xs for j, m in xs)]


@pytest.mark.parametrize("year", range(2020, 2027))
def test_first_part_never_comes_after_second(year):
    for dept in ("컴퓨터공학전공", "간호학과", "영어학과", "사회복지학과"):
        if year not in departments().get(dept, {"years": []})["years"]:
            continue
        cat = load_catalog(year, dept)
        for start in SLOTS[:7]:
            for plan in (planner.suggest(cat, UserState(year), start=start).plan,
                         planner.recommend(cat, UserState(year), start=start).plan,
                         planner.recommend(cat, UserState(year), start=start, focus="major").plan):
                assert not out_of_order(cat, plan), (dept, start)


def test_english_starting_in_second_semester():
    """2학기부터 계획해도 1학기에만 열리는 실용영어 I을 먼저 듣고 II는 그다음 2학기에 듣는다."""
    cat = load_catalog(2024)
    r = planner.recommend(cat, UserState(2024), start="3-2")
    english = [xs for key, xs in slots_by_series(cat, r.plan).items() if key[0] == "실용영어"]
    assert english and all(sorted(xs) == [(6, 1), (7, 2)] for xs in english)


def test_students_own_plan_is_kept_even_if_reversed():
    cat = load_catalog(2024)
    second = next(c.code for c in cat.generals if c.name.replace(" ", "") == "실용영어II(회화)초급")
    r = planner.recommend(cat, UserState(2024), plan={"1-2": [second]}, start="2-1")
    assert second in r.plan["1-2"]


def test_series_names():
    cat = load_catalog(2024)
    course = cat.majors[0]
    named = lambda n: series(replace(course, name=n))
    assert named("소프트웨어창의설계1(캡스톤디자인)")[1] == 1 and named("자기학습설계(Ⅱ)")[1] == 2
    assert named("공업수학 II")[0] == named("공업수학 I")[0]
    assert named("생활속의AI") is None and named("데이터베이스") is None


def test_general_semester_formats():
    """2020~2022학번 교양은 개설 학기가 숫자로만 적혀 있다."""
    c = load_catalog(2024).generals[0]
    expect = {"1": (True, False), "2": (False, True), "1.2": (True, True), "1,2학기": (True, True), "가을학기": (False, True),
              "봄,여름학기": (True, False), "": (True, True), "전체학기 (3학기제)": (True, True)}
    for text, want in expect.items():
        x = replace(c, semester=text)
        assert (offered(x, 1), offered(x, 2)) == want, text

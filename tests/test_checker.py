import pytest

from sugang.checker import evaluate
from sugang.data import UserState, available_years, load_catalog


def checks(report, group):
    return {c.label: c for c in report.groups[group]}


def test_empty_state_2026():
    cat = load_catalog(2026)
    r = evaluate(cat, UserState(2026))
    assert not r.ok
    assert r.groups["총 이수학점"][0].required == 130
    major = checks(r, "전공")
    assert major["전공 학점 (단수전공)"].required == 72
    assert len(major["전공필수 과목"].missing) == 16  # 학부 8 + 전공 8 과목
    la = checks(r, "교양필수")
    assert sum(c.required for c in la.values()) == 17
    assert set(la) == {"건학이념및인성", "외국어", "고전읽기", "AI·SW/인공지능시대의컴퓨팅적사고",
                       "AI·SW/실생활과코딩", "AI·SW/AI활용문제해결"}


def test_required_majors_and_liberal_arts_2026():
    cat = load_catalog(2026)
    state = UserState(2026)
    state.taken |= {c.code for c in cat.majors if c.category == "전공필수"}
    names = {"참삶의길 Ⅰ", "참삶의길 Ⅱ", "인성캠프", "실용중국어 I", "실용중국어 II", "독서와토론",
             "인공지능시대의컴퓨팅적사고", "C 프로그래밍기초", "AI 활용창의적문제해결"}
    picked = {}
    for c in cat.generals:
        if c.name in names and c.name not in picked:
            picked[c.name] = c.code
    state.taken |= set(picked.values())
    r = evaluate(cat, state)
    assert all(c.ok for c in r.groups["교양필수"]), [(c.label, c.earned) for c in r.groups["교양필수"]]
    major = checks(r, "전공")
    assert major["전공필수 과목"].ok
    assert major["전공 학점 (단수전공)"].earned == 24  # 학부 14 + 전공 10


def test_cross_listing_capped_at_21():
    from sugang.data import Course
    cat = load_catalog(2026)
    fake = [Course(code=f"9{i:05d}", name=f"x{i}", credits=3, category="크로스리스팅") for i in range(10)]
    cat.majors.extend(fake)
    state = UserState(2026, taken={c.code for c in fake})
    major = checks(evaluate(cat, state), "전공")
    assert major["전공 학점 (단수전공)"].earned == 21


@pytest.mark.parametrize("year", available_years())
def test_every_year_has_matching_liberal_arts_courses(year):
    cat = load_catalog(year)
    from sugang.checker import _liberal_arts_rules
    for label, need, match in _liberal_arts_rules(cat):
        assert need > 0
        assert any(match(c) for c in cat.generals), f"{year} {label}: 매칭되는 교양 과목 없음"


def test_2020_software_area_uses_old_name():
    """2020~2021학번의 '소프트웨어' 영역은 2022학번부터의 'AI·SW'와 같은 방식으로 판정한다."""
    from sugang.checker import _liberal_arts_rules
    labels = [label for label, need, match in _liberal_arts_rules(load_catalog(2020))]
    assert {"소프트웨어/공통", "소프트웨어/계열", "소프트웨어/학과선정"} <= set(labels)
    assert "교사와인성교육" not in labels  # 0학점 칸은 요건이 아니다


def all_dept_years():
    from sugang.data import departments
    return [(d, y) for d, info in departments().items() for y in info["years"]]


@pytest.mark.parametrize("dept,year", all_dept_years())
def test_every_department_loads_and_is_judgeable(dept, year):
    """모든 학과·학번: 자료를 읽고, 전공 과목이 있고, 교양 요건은 과목으로 채우거나 직접 체크할 수 있다."""
    from sugang.checker import _liberal_arts_rules
    cat = load_catalog(year, dept)
    assert cat.credits["department"] == dept
    assert 100 <= cat.credits["graduation_credits"] <= 140
    assert cat.credits["major"]["단수"] > 0
    assert any(c.category in ("전공필수", "전공선택") for c in cat.majors)
    report = evaluate(cat, UserState(year))
    la = {c.label: c for c in report.groups["교양필수"]}
    for label, need, match in _liberal_arts_rules(cat):
        assert need > 0
        assert any(match(c) for c in cat.generals) or la[label].self_key


def cert_labels(year, dept, **cert):
    cat = load_catalog(year, dept)
    return {c.label: c for c in evaluate(cat, UserState(year, cert=cert)).groups["졸업인증제"]}


def test_department_without_requirement_has_only_social_service():
    """학사공지 <표2>에 없는 학과는 학과지정요건이 없다."""
    assert list(cert_labels(2026, "간호학과")) == ["사회봉사 32시간 (사랑나눔 12시간 포함)"]


def test_department_requirement_starts_from_notice_year():
    """소프트웨어융합학과는 21학번부터 적용: 2020학번은 해당 없음."""
    assert len(cert_labels(2020, "소프트웨어융합학과")) == 1
    assert len(cert_labels(2021, "소프트웨어융합학과")) > 1


def test_department_requirement_areas_or_single_box():
    """세부 항목(areas)이 있으면 영역별로, 없으면 '학과지정요건' 한 칸을 직접 체크한다."""
    import tomllib
    from sugang.data import DATA, departments
    depts = tomllib.loads((DATA / "requirements" / "certification.toml").read_text(encoding="utf-8"))["department"]
    supported = departments()
    for name, d in depts.items():
        years = [y for y in supported.get(name, {}).get("years", []) if y >= d.get("applies_from_year", 0)]
        if not years:
            continue
        labels = cert_labels(years[-1], name)
        if d.get("areas"):
            assert [a["name"] for a in d["areas"]] == [l for l in labels if not l.startswith("사회봉사")], name
            for a in d["areas"]:
                assert a["options"] and 1 <= a.get("required", 1) <= len(a["options"]), name
        else:
            assert "학과지정요건" in labels, name
            assert cert_labels(years[-1], name, department=True)["학과지정요건"].ok


def test_cs_department_areas_keep_old_keys():
    """컴퓨터공학전공은 예전 저장 키(area1.N, area2.N)를 그대로 쓴다."""
    got = cert_labels(2026, "컴퓨터공학전공", **{"area1.0": True, "area2.0": True, "area2.1": True})
    assert all(c.ok for l, c in got.items() if l.startswith("학과영역"))


def test_school_common_courses_merged_once():
    """학부 1학년 공통 과목은 합치되, 학부 페이지가 전공 과목까지 싣는 곳은 겹치지 않게."""
    cs = load_catalog(2026)
    assert any(c.name == "이산수학" for c in cs.majors)            # 컴퓨터소프트웨어학부 공통
    intl = load_catalog(2026, "인공지능컴퓨터전공")               # 인터내셔널학부 소속
    assert len(intl.majors) < 40


def test_exempting_area_waives_others():
    """전기공학과: 언어 1 + 자격증 1, 또는 기타 1개(충족 시 언어·자격증 면제)."""
    def ok(**cert):
        got = cert_labels(2026, "전기공학과", **cert)
        return all(c.ok for l, c in got.items() if l.startswith("학과영역"))
    assert not ok()
    assert not ok(**{"area1.0": True})                      # 언어만
    assert ok(**{"area1.0": True, "area2.1": True})          # 언어 + 자격증
    assert ok(**{"area3.0": True})                           # 기타만 → 면제


def test_either_or_areas_need_one():
    """경영학과: A에서 1개 또는 B에서 2개 — 아무것도 안 채우면 미충족."""
    def ok(**cert):
        got = cert_labels(2026, "경영학과", **cert)
        return all(c.ok for l, c in got.items() if l.startswith("학과영역"))
    assert not ok()
    assert not ok(**{"area2.0": True})                        # B 1개뿐
    assert ok(**{"area1.0": True})
    assert ok(**{"area2.0": True, "area2.1": True})

"""MCP 서버 도구: 함수로 직접 불러 확인한다(전송 계층은 SDK가 맡는다)."""

import pytest
from mcp.server.mcpserver.exceptions import ToolError

from sugang import mcp_server as m


def test_list_departments_by_year():
    r = m.list_departments(2026)
    assert r["count"] == len(r["departments"]) > 50
    assert all(2026 in d["years"] for d in r["departments"])


def test_requirements_department_rule():
    assert m.get_requirements(2021, "경영학과")["department_requirement"]["areas"]
    assert m.get_requirements(2020, "소프트웨어융합학과")["department_requirement"] is None


def test_check_graduation_accepts_names_and_codes():
    code = m.search_courses(2024, query="자료구조", category="전공선택")["courses"][0]["code"]
    r = m.check_graduation(2024, [code, "이산수학", "없는과목"], cert={"social_service": True})
    assert r["matched_courses"] == 2 and r["unknown_courses"] == ["없는과목"]
    social = [c for g in r["groups"] for c in g["checks"] if "사회봉사" in c["label"]]
    assert social and social[0]["ok"]


def test_recommend_plan_starts_at_given_semester():
    r = m.recommend_plan(2024, [], start="3-1")
    assert r["semesters"][0]["semester"] == "3학년 1학기"
    assert all(c["reason"] for s in r["semesters"] for c in s["courses"])


def test_unknown_year_or_dept_is_tool_error():
    with pytest.raises(ToolError):
        m.check_graduation(2015, [])
    with pytest.raises(ToolError):
        m.get_requirements(2024, "없는학과")

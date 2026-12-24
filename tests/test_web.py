from fastapi.testclient import TestClient

from sugang import planner
from sugang.data import UserState, load_catalog
from sugang.web import app

client = TestClient(app)


def test_years_and_catalog():
    years = client.get("/api/years").json()
    assert 2026 in years
    cat = client.get("/api/catalog/2026").json()
    assert cat["credits"]["graduation_credits"] == 130
    assert cat["slots"][0] == "1-1" and len(cat["slots"]) == 8
    assert all(len(c["offered"]) == 2 for c in cat["courses"])
    assert client.get("/api/catalog/1999").status_code == 404


def test_evaluate_counts_plan_separately():
    cat = load_catalog(2026)
    req = [c.code for c in cat.majors if c.category == "전공필수"]
    r = client.post("/api/evaluate", json={"year": 2026, "taken": req[:2], "plan": {"2-1": req[2:]}}).json()
    cur = {c["label"]: c for g in r["current"]["groups"] for c in g["checks"]}
    pl = {c["label"]: c for g in r["planned"]["groups"] for c in g["checks"]}
    assert not cur["전공필수 과목"]["ok"] and len(cur["전공필수 과목"]["candidates"]) == len(req) - 2
    assert pl["전공필수 과목"]["ok"]


def test_suggest_fills_requirements_without_overload():
    cat = load_catalog(2026)
    s = planner.suggest(cat, UserState(2026), start="1-1", max_credits=18)
    by = cat.by_code()
    assert not s.unplaced
    for slot, codes in s.plan.items():
        assert sum(by[c].credits for c in codes) <= 18
        for c in codes:  # 개설 학기에만 배치
            assert planner.offered(by[c], int(slot[-1]))
    r = planner.evaluate(cat, planner.planned_state(UserState(2026), s.plan))
    assert all(c.ok for g in ("전공", "교양필수") for c in r.groups[g])


def test_suggest_keeps_existing_plan_and_starts_later():
    cat = load_catalog(2026)
    keep = next(c.code for c in cat.majors if c.category == "전공선택" and c.year == "4")
    s = planner.suggest(cat, UserState(2026), plan={"4-2": [keep]}, start="3-1")
    assert keep in s.plan["4-2"]
    assert not any(s.plan[x] for x in planner.SLOTS[:4])


def test_suggest_picks_one_level_of_leveled_courses():
    cat = load_catalog(2026)
    s = planner.suggest(cat, UserState(2026))
    by = cat.by_code()
    names = [planner.base_name(by[c]) for c in s.added]
    assert len(names) == len(set(names))


def test_load_env_does_not_override(tmp_path, monkeypatch):
    from sugang.web import load_env

    env = tmp_path / ".env"
    env.write_text('# 주석\nSUGANG_PORT=9001\nSUGANG_HOST="0.0.0.0"\n', encoding="utf-8")
    monkeypatch.delenv("SUGANG_PORT", raising=False)
    monkeypatch.setenv("SUGANG_HOST", "127.0.0.1")
    load_env(env)
    import os
    assert os.environ["SUGANG_PORT"] == "9001"
    assert os.environ["SUGANG_HOST"] == "127.0.0.1"  # 실제 환경변수가 우선


def test_recommend_fills_graduation_credits_with_reasons():
    """추천 플랜은 졸업학점까지 학기별로 채우고, 넣은 과목마다 이유를 단다."""
    from sugang.planner import SLOTS
    r = client.post("/api/recommend", json={"year": 2026, "taken": [], "plan": {}, "start": "1-1"}).json()
    by = {c["code"]: c for c in client.get("/api/catalog/2026").json()["courses"]}
    loads = [sum(by[k]["credits"] for k in r["plan"][s]) for s in SLOTS]
    assert r["elective_needed"] == 0
    assert max(loads) <= 18 and min(loads) > 0          # 학기마다 고르게, 한도 안에서
    assert set(r["reasons"]) == set(r["added"])
    langs = {by[k]["name"][:4] for s in SLOTS for k in r["plan"][s] if "외국어" in by[k]["section"]}
    assert langs == {"실용영어"}                         # 외국어는 한 언어로
    bad = client.post("/api/recommend", json={"year": 2026, "taken": [], "plan": {}, "focus": "x"})
    assert bad.status_code == 422


def test_recommend_keeps_existing_plan():
    mine = {"3-1": ["111532"]}
    r = client.post("/api/recommend", json={"year": 2026, "taken": [], "plan": mine, "start": "1-1"}).json()
    assert "111532" in r["plan"]["3-1"] and "111532" not in r["added"]


def test_departments_api_and_dept_catalog():
    depts = client.get("/api/departments").json()
    names = {d["name"] for d in depts}
    assert {"컴퓨터공학전공", "경영학과", "간호학과"} <= names
    assert client.get("/api/years", params={"dept": "경영학과"}).json()
    cat = client.get("/api/catalog/2026", params={"dept": "경영학과"}).json()
    assert cat["dept"] == "경영학과" and cat["credits"]["department"] == "경영학과"
    assert client.get("/api/catalog/2026", params={"dept": "없는학과"}).status_code == 404
    r = client.post("/api/recommend", json={"year": 2026, "dept": "경영학과", "taken": [], "plan": {}}).json()
    assert r["added"] and r["elective_needed"] == 0

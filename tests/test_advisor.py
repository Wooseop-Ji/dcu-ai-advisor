"""AI 상담: 가짜 Gemini로 도구 연결, 답변 검사, 개인정보, 횟수 제한을 확인한다. 외부로 요청하지 않는다."""

import json

import pytest
from fastapi.testclient import TestClient

from sugang import advisor, web
from sugang.advisor import Gemini, RateLimiter, Student, Unavailable, ask, mask_pii, ungrounded_numbers
from sugang.data import UserState, load_catalog

client = TestClient(web.app)


@pytest.fixture(autouse=True)
def fresh_models():
    advisor._cooldown.clear()


def call(name, **args):
    return {"functionCall": {"id": f"id-{name}", "name": name, "args": args}}


def final(text, kind="answer", **kw):
    return call("final_answer", kind=kind, text=text, **kw)


class Fake:
    """미리 정한 차례대로 답하는 모델. 받은 요청을 모두 적어 둔다."""

    def __init__(self, *turns):
        self.turns, self.bodies, self.models = list(turns), [], []

    def __call__(self, model, body, timeout):
        self.models.append(model)
        self.bodies.append(json.loads(json.dumps(body)))
        t = self.turns.pop(0) if len(self.turns) > 1 else self.turns[0]
        if isinstance(t, Exception):
            raise t
        parts = t if isinstance(t, list) else [t]
        return {"candidates": [{"content": {"role": "model", "parts": parts}}], "usageMetadata": {"promptTokenCount": 10}}

    def sent(self):
        return json.dumps(self.bodies, ensure_ascii=False)


def student(year=2026, dept="컴퓨터공학전공", taken=("이산수학", "C프로그래밍"), **kw):
    cat = load_catalog(year, dept)
    codes = {c.code for c in cat.majors if c.name in taken}
    return Student(cat, UserState(year, codes, 0, {}), start="2-1", **kw)


def run(fake, question="재수강 몇 번까지 돼?", who=None, history=None):
    return ask(who or student(), question, history, Gemini(fake))


def test_rule_answer_carries_verified_source():
    r = run(Fake(final("과목당 1회만 할 수 있어요.", citations=["reg-1011-제14조"])))
    assert r["kind"] == "answer"
    src = r["sources"][0]
    assert src["id"] == "reg-1011-제14조" and "1회" in src["text"] and src["url"].startswith("https://")


def test_invented_citation_or_number_is_never_shown():
    for bad in (final("1회예요.", citations=["reg-9999-제1조"]),          # 없는 조항
                final("과목당 7회까지 돼요.", citations=["reg-1011-제14조"]),  # 근거에 없는 숫자
                final("아마 될 거예요.")):                                # 근거 없음
        fake = Fake(bad)
        r = run(fake)
        assert r["kind"] == "blocked" and r["text"] == advisor.UNGROUNDED and not r["sources"]
        assert len(fake.bodies) == 2  # 고칠 기회는 한 번


def test_answer_can_be_corrected_once():
    fake = Fake(final("과목당 7회까지 돼요.", citations=["reg-1011-제14조"]), final("1회예요.", citations=["reg-1011-제14조"]))
    assert run(fake)["text"] == "1회예요."
    assert "7회" in fake.bodies[1]["contents"][-1]["parts"][0]["functionResponse"]["response"]["error"]


def test_status_comes_from_checker_and_keeps_model_content():
    signed = {**call("get_my_status"), "thoughtSignature": "sig"}
    fake = Fake(signed, final("졸업까지 126학점 남았어요."))
    r = run(fake, "몇 학점 남았어?")
    status = fake.bodies[1]["contents"][-1]["parts"][0]["functionResponse"]
    total = next(c for c in status["response"]["result"]["requirements"] if c["requirement"] == "졸업 학점")
    assert status["id"] == "id-get_my_status" and total["remaining"] == 126
    assert fake.bodies[1]["contents"][-2]["parts"][0]["thoughtSignature"] == "sig"  # 받은 그대로 돌려보낸다
    assert r["kind"] == "answer" and r["sources"][0]["type"] == "calc"


def test_course_history_is_sent_only_when_needed():
    fake = Fake(final("1회예요.", citations=["reg-1011-제14조"]))
    run(fake)
    assert "이산수학" not in fake.sent()


def test_model_cannot_change_student():
    fake = Fake(call("get_my_status", year=2020, dept="경영학과"), final("알 수 없어요.", kind="guide"))
    run(fake, "나 졸업 돼?")
    assert "인자가 잘못" in fake.bodies[1]["contents"][-1]["parts"][0]["functionResponse"]["response"]["error"]
    names = {n for t in advisor.TOOLS for n in t.get("parameters", {}).get("properties", {})}
    assert not names & {"year", "dept", "taken", "cert", "extra_credits"}


def test_what_if_reports_change_without_touching_state():
    s = student()
    before = set(s.state.taken)
    out = advisor.Toolbox(s).what_if(["자바프로그래밍", "이산수학", "없는과목"])
    total = next(c for c in out["changed"] if c["requirement"] == "졸업 학점")
    assert total["earned_after"] - total["earned_before"] == 2
    assert [c["name"] for c in out["added"]] == ["자바프로그래밍"]
    assert [c["name"] for c in out["already_taken"]] == ["이산수학"] and out["not_in_curriculum"] == ["없는과목"]
    assert s.state.taken == before


def test_only_shown_untaken_courses_can_be_added_to_plan():
    s = student()
    java = next(c.code for c in s.cat.majors if c.name == "자바프로그래밍")
    done = next(iter(s.state.taken))
    fake = Fake(call("search_courses", query="프로그래밍"), final("자바프로그래밍을 권해요.", courses=[java, done, "000000"]))
    assert run(fake, "뭐 들을까?", s)["courses"] == [java]


@pytest.mark.parametrize("year,dept", [(2020, "심리학과"), (2022, "간호학과"), (2026, "컴퓨터공학전공")])
def test_rules_and_tools_work_for_each_year(year, dept):
    box = advisor.Toolbox(student(year, dept, taken=()))
    for q in ("졸업학점", "균형교양", "전공필수"):
        box.add_rules(q)
    assert box.articles and all(a.applies_to(year) for a in box.articles.values())
    assert box.recommend_plan()["semesters"] and not box.get_my_status()["all_ok"]


def test_private_details_are_masked_before_sending():
    text = "010-1234-5678 a.b@cu.ac.kr 040101-3123456 학번 24123456 과목 111373"
    masked = mask_pii(text)
    assert "111373" in masked and not any(x in masked for x in ("1234-5678", "cu.ac.kr", "3123456", "24123456"))
    fake = Fake(final("도와드릴 수 없어요.", kind="refuse"))
    run(fake, f"내 번호는 {text}", history=[{"role": "user", "text": text}, {"role": "model", "text": "네"}])
    assert "1234-5678" not in fake.sent() and "24123456" not in fake.sent()


def test_number_check():
    assert ungrounded_numbers("18학점 남았고 2학기에 3과목 들어요", ['{"remaining": 18.0, "n": 3}']) == []
    assert ungrounded_numbers("문의 053-850-1111, 평점 4.2점", ["053-850-2222 평점 4.3"]) == ["053-850-1111", "4.2점"]


def test_falls_back_to_second_model_then_gives_up():
    fake = Fake(Unavailable("503"), final("1회예요.", citations=["reg-1011-제14조"]))
    r = run(fake)
    assert r["model"] == advisor.FALLBACK_MODEL and fake.models == [advisor.MODEL, advisor.FALLBACK_MODEL]
    run(again := Fake(final("1회예요.", citations=["reg-1011-제14조"])))
    assert again.models == [advisor.FALLBACK_MODEL]  # 방금 실패한 모델은 잠시 쉰다
    with pytest.raises(advisor.AdvisorError):
        run(Fake(Unavailable("429")))


def test_blocked_or_empty_model_reply_and_endless_tools():
    assert run(Fake([]))["kind"] == "blocked"
    fake = Fake(call("get_my_status"))
    assert run(fake)["kind"] == "blocked" and len(fake.bodies) == advisor.MAX_ROUNDS
    assert fake.bodies[-1]["toolConfig"]["functionCallingConfig"]["allowedFunctionNames"] == ["final_answer"]


def test_rate_limits():
    now = [0.0]
    lim = RateLimiter(per_minute=2, per_day=3, total_per_day=4, clock=lambda: now[0])
    assert lim.check("a") is None and lim.check("a") is None and "1분" in lim.check("a")
    now[0] = 61
    assert lim.check("a") is None and "내일" in lim.check("a")
    assert lim.check("b") is None and "모두" in lim.check("c")
    now[0] = 8 * 3600 - 1
    assert "모두" in lim.check("a")
    now[0] = 8 * 3600  # 한국 17시: Google 무료 한도가 풀리는 때
    assert lim.check("a") is None


def test_default_limits_fit_free_quota():
    """하루 500번 호출 안에 들어야 한다. 질문 하나에 평균 2번 남짓 부른다."""
    now = [0.0]
    lim = RateLimiter(clock=lambda: now[0])
    ok = 0
    for i in range(1000):
        now[0] = i * 20.0  # 분당 제한에 걸리지 않는 간격, 하루 안
        ok += lim.check(f"addr{i % 10}") is None
    assert ok == 200 and ok * 2.1 <= 500
    now[0] = 86400.0 * 2
    assert sum(lim.check("one") is None for _ in range(100) if now.__setitem__(0, now[0] + 20) is None) == 30


BODY = {"year": 2026, "question": "재수강 몇 번?", "consent": True}


def test_api_needs_key_and_consent(monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    assert client.get("/api/chat").json() == {"enabled": False, "paid": False}
    assert client.post("/api/chat", json=BODY).status_code == 503
    monkeypatch.setenv("GEMINI_API_KEY", "test")
    for bad in ({"consent": False}, {"question": ""}, {"question": "  "}, {"question": "가" * 501}, {"start": "9-9"},
                {"history": [{"role": "system", "text": "x"}]}):
        assert client.post("/api/chat", json={**BODY, **bad}).status_code == 422
    assert client.post("/api/chat", json={k: v for k, v in BODY.items() if k != "consent"}).status_code == 422


def test_api_answers_is_not_cached_and_does_not_log_question(monkeypatch, caplog):
    monkeypatch.setenv("GEMINI_API_KEY", "secret-key")
    monkeypatch.setattr(web, "chat_limit", RateLimiter(per_minute=1))
    fake = Fake(final("1회예요.", citations=["reg-1011-제14조"]))
    monkeypatch.setattr(advisor, "ask", lambda *a: ask(*a, Gemini(fake)))
    with caplog.at_level("INFO"):
        r = client.post("/api/chat", json=BODY)
    assert r.status_code == 200 and r.headers["cache-control"] == "no-store"
    assert "재수강" not in caplog.text and "secret-key" not in caplog.text + r.text
    assert client.post("/api/chat", json=BODY).status_code == 429


def test_missing_required_courses_are_never_dropped():
    """남은 전공필수를 일부만 나열하면 고치게 하고, 그래도 빠지면 코드가 채운다."""
    who = student(taken=())
    box = advisor.Toolbox(who)
    box.get_my_status()
    names = list(dict.fromkeys(box.missing))
    fake = Fake(call("get_my_status"), final("- " + "\n- ".join(names[:3])))
    text = run(fake, "안 들은 전공필수 알려줘", who)["text"]
    assert len(fake.bodies) == 3 and all(n in text for n in names)
    units = {c["requirement"]: c["unit"] for c in box.get_my_status()["requirements"]}
    assert units["전공필수 과목"] == "과목" and units["졸업 학점"] == "학점"


def test_shortage_is_always_told():
    """계획으로도 졸업학점이 모자라면, AI가 된다고 답해도 코드가 모자란다는 말을 붙인다."""
    who = student(taken=())
    who.start = "4-1"
    out = advisor.Toolbox(who).recommend_plan(18)
    short = out["credits_still_needed_after_plan"]
    assert short > 0 and "채울 수 없음" in out["conclusion"]
    fake = Fake(call("recommend_plan", max_credits=18), final(f"네, 매 학기 {short:g}학점씩 들으면 졸업할 수 있어요."))
    assert f"{short:g}학점 모자라요" in run(fake, "두 학기 만에 졸업돼?", who)["text"]
    assert len(fake.bodies) == 3


def test_certification_is_spelled_out():
    has = advisor.Toolbox(student(2024, "컴퓨터공학전공"))
    has.s.state.cert["area1.1"] = True
    lines = " ".join(has.get_my_status()["certification"])
    assert "체크한 항목: 정보처리기사" in lines and "2개 더 필요" in lines
    assert "학과지정요건(자격증 등)이 없음" in " ".join(advisor.Toolbox(student(2025, "사회복지학과")).get_my_status()["certification"])


def test_other_students_get_no_personal_judgement():
    cat = load_catalog(2024, "컴퓨터공학전공")
    for q in ("건축학과인데 계획 짜줘", "나 2018학번인데 뭐 남았어?", "경영학과 학생인데 졸업 돼?", "22학번이야. 뭐 들어?"):
        assert advisor.mismatch(q, cat), q
    for q in ("간호학과로 전과할 수 있어?", "24학번인데 뭐 남았어?", "컴퓨터공학전공인데 뭐 들어?", "복수전공인데 조기졸업 돼?", "전공 몇 학점?"):
        assert not advisor.mismatch(q, cat), q
    assert "지원하지 않는다" in advisor.mismatch("2018학번인데", cat) and "학과를 바꾸라고" in advisor.mismatch("경영학과인데", cat)
    fake = Fake(call("recommend_plan"), final("학과 사무실에서 확인해 주세요.", kind="guide"))
    r = run(fake, "건축학과인데 계획 짜줘", student(2024))
    assert "쓸 수 없는" in fake.sent() and "소프트웨어창의설계1" not in fake.sent() and r["courses"] == []


@pytest.mark.parametrize("dept,base", [("컴퓨터공학전공", 19), ("간호학과", 20), ("경영학과", 17)])
def test_semester_load_is_given_by_code(dept, base):
    line = advisor.semester_load(load_catalog(2024, dept))
    assert f"최대 신청학점은 {base}학점" in line and f"{base + 3}학점까지" in line


def test_next_guide_section_comes_along():
    box = advisor.Toolbox(student(2024))
    box.add_rules("토익 750점이면 실용영어 안 들어도 돼?")
    assert "guide-교양필수교과목대체인정-4" in box.articles


def test_other_school_is_noticed():
    for q in ("영남대는 재수강 몇 번까지 돼?", "계명대학교 졸업학점 알려줘"):
        assert advisor.other_school(q)
    for q in ("대구가톨릭대학교 재수강 규정", "대구가톨릭대는 몇 학점이야?", "사범대 졸업학점", "공대에서 전과", "군대 휴학", "대구가대 재수강"):
        assert not advisor.other_school(q), q
    fake = Fake(final("우리 대학 자료만 있어요.", kind="refuse"))
    run(fake, "영남대는 재수강 몇 번까지 돼?")
    assert "영남대 규정 자료는 없다" in fake.sent()


@pytest.mark.parametrize("dept, ways", [("경영학과", 2), ("회계세무학과", 2), ("전기공학과", 2), ("군사학과", 2), ("컴퓨터공학전공", 0)])
def test_either_or_certification_is_stated(dept, ways):
    """A 또는 B인 학과에서 둘 다 필요하다고 답하지 않게, 하나만 채우면 된다고 알린다."""
    lines = [x for x in advisor.Toolbox(student(2026, dept)).get_my_status()["certification"] if "하나만 채우면 됨" in x]
    assert len(lines) == bool(ways)
    if ways:
        assert f"{ways}가지" in lines[0] and lines[0].count("[") == ways


def test_what_if_warns_about_courses_not_open_next_semester():
    s = student(2026)
    s.start = "2-1"
    box = advisor.Toolbox(s, "다음 학기에 자료구조랑 컴퓨터구조 들으면 전공학점 얼마가 돼?")
    first = box.what_if(["자료구조", "컴퓨터구조"])["conclusion"][0]
    assert "컴퓨터구조" in first and "2학기에만" in first and len(box.must) == 1
    fine = advisor.Toolbox(s, "다음 학기에 자료구조 들으면?")
    assert "들을 수 없음" not in " ".join(fine.what_if(["자료구조"])["conclusion"]) and not fine.must


def eval_box(cid, name="cases"):
    """평가 문항의 가상 학생으로 만든 도구 상자."""
    import importlib.util
    from pathlib import Path
    root = Path(__file__).resolve().parent.parent
    spec = importlib.util.spec_from_file_location("eval_run", root / "scripts/eval_run.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    cases = json.loads((root / f"eval/{name}.json").read_text(encoding="utf-8"))
    profiles = json.loads((root / "eval/profiles.json").read_text(encoding="utf-8"))
    if name != "cases":
        cases, profiles = cases["cases"], cases["profiles"]
    case = next(c for c in cases if c["id"] == cid)
    return advisor.Toolbox(mod.student(case, profiles), case["question"])


@pytest.mark.parametrize("cid, tool, wrong, added", [
    ("G06", "get_my_status", "소속계열 2학점과 타계열 1과목이 필요해요.", ["예체능", "2학점"]),
    ("G06", "get_my_status", "예체능(예술과문화) 과목을 2학점 들으세요.", ["소속계열(자연공학)", "수리과학의이해와탐구"]),
    ("G06", "get_my_status", "소속계열 2학점과, 다른 계열(예체능, 자연공학 등) 2학점이 필요해요.", ["타계열은 예체능(예술과문화) 과목으로 2학점"]),
    ("G08", "get_my_status", "아니요. 학과영역 2가 남았어요. TOPCIT 2회 응시 등을 하세요.", ["2개를 더"]),
    ("G11", "get_my_status", "네, A영역으로 인정돼요.", ["더 채우지 않아도"]),
    ("G14", "get_my_status", "아니요. 사회봉사만 채우면 돼요.", ["32시간"]),
    ("G15", "get_my_status", "아니요, 듣지 않아도 돼요.", ["전공 학점 (단수전공) 2학점", "외국어 4학점"]),
    ("P02", "recommend_plan", "네, 두 학기면 채울 수 있어요.", ["34학점"]),
])
def test_left_out_conclusions_are_added(cid, tool, wrong, added):
    """평가에서 빠뜨린 결론: AI가 다시 빠뜨리면 코드가 붙이고, 이미 말했으면 붙이지 않는다."""
    s = eval_box(cid)
    text = run(Fake(call(tool), final(wrong)), s.question, s.s)["text"]
    assert text != wrong and all(a in text for a in added), text
    assert run(Fake(call(tool), final(text)), s.question, s.s)["text"] == text


def test_status_says_required_and_earned():
    assert "졸업 학점 130 중 22 이수, 108학점 남음" in eval_box("G01").get_my_status()["conclusion"]


@pytest.mark.parametrize("cid, article", [("G10", "reg-1793-부칙54"), ("G13", "reg-1793-부칙54"), ("G15", "reg-1793-부칙53")])
def test_waived_course_comes_with_its_article(cid, article):
    box = eval_box(cid)
    assert article in {w["article_id"] for w in box.get_my_status()["waivers"]} and article in box.articles


def test_no_waiver_without_transition():
    assert "waivers" not in eval_box("G01").get_my_status()


@pytest.mark.parametrize("text, cited", [("102학점 남았어요.", []), ("계열필수는 이수하지 않아도 돼요. 102학점 남았어요.", ["reg-1793-부칙54"])])
def test_waiver_article_is_cited_only_when_told(text, cited):
    s = eval_box("G12")
    r = run(Fake(call("get_my_status"), final(text, citations=["reg-1793-부칙54"])), s.question, s.s)
    assert [x["id"] for x in r["sources"] if x["type"] == "rule"] == cited


def test_uncited_number_gets_its_article():
    """인용한 조항에 없는 숫자는 그 숫자가 있는 조항을 근거로 붙인다. 3배로 적힌 FAQ가 아니라 4배로 적힌 본문을 고른다."""
    s = eval_box("R19")
    text = "전공은 주당 수업횟수의 4배까지예요. 졸업예정학기에는 제한이 없고, 지각 3회는 결석 1회로 산정해요."
    r = run(Fake(final(text, citations=["reg-1011-제23조"])), s.question, s.s)
    assert [x["id"] for x in r["sources"]] == ["reg-1011-제23조", "guide-시험과성적평가-3-2"]
    r = run(Fake(final("전공은 주당 수업횟수의 4배까지예요.", citations=["reg-1011-제23조"])), s.question, s.s)
    assert [x["id"] for x in r["sources"]] == ["reg-1011-제23조"]


def test_old_table_is_not_cited_with_waiver():
    s = eval_box("G13")
    fake = Fake(call("get_my_status"), call("search_rules", query="AI·SW 계열필수 학과선정 이수기준"),
                final("계열필수는 이수하지 않아도 돼요.", citations=["reg-1793-부칙54", "hb-2023-3-다-4"]))
    s.add_rules("AI·SW 계열필수 학과선정 이수기준")
    r = run(fake, s.question, s.s)
    assert [x["id"] for x in r["sources"] if x["type"] == "rule"] == ["reg-1793-부칙54"]


def test_semester_limit_mentions_base():
    s = eval_box("R04")
    text = run(Fake(final("최대 22학점까지 신청할 수 있어요.", citations=["reg-1010-제39조"])), s.question, s.s)["text"]
    assert "19학점" in text


@pytest.mark.parametrize("cid, wrong, new, article", [
    ("M19", "문제해결과 컴퓨팅적사고를 신청하면 됩니다.", "인공지능시대의컴퓨팅적사고", "reg-1793-부칙57"),
    ("M20", "외국어 4학점, AI·SW (문제해결과 컴퓨팅적 사고) 2학점이 남았어요.", "인공지능시대의컴퓨팅적사고", "reg-1793-부칙57"),
    ("M13", "참삶의길을 들으면 돼요.", "참삶의길 Ⅱ", "reg-1793-부칙54"),
])
def test_closed_course_is_replaced(cid, wrong, new, article):
    """이제 열리지 않는 과목을 들으라고 하면 대신 들을 과목과 근거를 붙인다."""
    s = eval_box(cid, "holdout2")
    r = run(Fake(call("get_my_status"), final(wrong)), s.question, s.s)
    assert new in r["text"] and article in [x["id"] for x in r["sources"] if x["type"] == "rule"]
    ok = f"{new}을(를) 들으면 돼요."
    assert run(Fake(call("get_my_status"), final(ok, citations=[article])), s.question, s.s)["text"] == ok


def test_taken_course_is_not_called_closed():
    s = eval_box("M12", "holdout2").s
    assert not advisor.stale_courses("문제해결과컴퓨팅적사고는 이미 들었어요. 가톨릭사상도 들었어요.", s)


def test_either_or_is_told_when_both_areas_are_listed():
    s = eval_box("M24", "holdout2")
    both = "네, 가능해요. 졸업인증제(사회봉사 32시간, 학과영역 A 자격증 1개, 학과영역 B 자격증 2개)도 남았어요. 98학점 남음."
    r = run(Fake(call("get_my_status"), final(both)), s.question, s.s)
    assert "2가지 방법 중 하나만" in r["text"]
    assert "하나만" not in run(Fake(call("get_my_status"), final("네, 98학점 남았어요.")), s.question, s.s)["text"]


def test_own_field_needs_named_courses():
    s = eval_box("M14", "holdout2")
    r = run(Fake(call("get_my_status"), final("아니요, 소속계열 2학점이 남았어요.")), s.question, s.s)
    assert "인문학의이해와탐구" in r["text"]


def test_omission_in_last_round_does_not_block_answer():
    s = eval_box("M30", "holdout2")
    turns = [call("get_my_status")] * (advisor.MAX_ROUNDS - 1) + [final("아니요, 처리할 수 없어요.")]
    r = run(Fake(*turns), s.question, s.s)
    assert r["kind"] == "answer" and "32시간" in r["text"]

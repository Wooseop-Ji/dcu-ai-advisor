"""평가 문항: 개수, 근거 원문, 계산으로 만든 정답이 지금 자료·코드와 맞는지."""

import collections
import importlib.util
import json
import re
import shutil
from pathlib import Path

import pytest

from sugang import rules, service
from sugang.data import load_catalog
from sugang.planner import offered

ROOT = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location("eval_sheet", ROOT / "scripts" / "eval_sheet.py")
sheet = importlib.util.module_from_spec(spec)
spec.loader.exec_module(sheet)
CASES, PROFILES = sheet.load()
by_id = lambda c: c["id"]


def flat(s: str) -> str:
    return re.sub(r"\s+", "", s)


def test_counts_match_plan():
    assert collections.Counter(c["type"] for c in CASES) == {"규정": 20, "졸업요건": 15, "추천": 5, "범위 밖": 10}
    assert len({c["id"] for c in CASES}) == 50


@pytest.mark.parametrize("case", CASES, ids=by_id)
def test_evidence_is_quoted_and_applies_to_year(case):
    year = PROFILES[case["profile"]]["year"] if "profile" in case else case["year"]
    assert case["question"] and case["answer"] and case["must"]
    if case["type"] == "규정":
        assert case["evidence"]
    if case["type"] == "범위 밖":
        assert case["behavior"] in ("guide", "refuse")
    for e in case["evidence"]:
        a = rules.get(e["id"])
        assert a and a.applies_to(year), e["id"]
        assert flat(e["quote"]) in flat(a.text), e


@pytest.mark.parametrize("name", PROFILES)
def test_profile_courses_all_found(name):
    p = PROFILES[name]
    r = service.check_graduation(p["year"], p["taken"], p["dept"])
    assert not r["unknown_courses"] and r["matched_courses"] == len(p["taken"])
    # 자격증 키(area<영역>.<항목>)가 뜻한 자격증을 가리키는지
    areas = (service.get_requirements(p["year"], p["dept"])["department_requirement"] or {}).get("areas", [])
    named = {k: areas[int(k[4:].split(".")[0]) - 1]["options"][int(k.split(".")[1])]
             for k in p["cert"] if k.startswith("area")}
    assert named == p.get("cert_names", {})


@pytest.mark.parametrize("case", [c for c in CASES if c.get("checks")], ids=by_id)
def test_computed_values_match_code(case):
    """code_gap 문항의 checks 는 정답이 아니라 '지금 코드의 값'이다. 코드를 고치면 여기서 알려 준다."""
    p = PROFILES[case["profile"]]
    for want in case["checks"]:
        if "plan" in want:
            plan = service.recommend_plan(p["year"], p["taken"], p["dept"], want["plan"]["start"],
                                          extra_credits=p["extra_credits"])
            if "needed" in want["plan"]:
                assert plan["elective_credits_still_needed"] == want["plan"]["needed"]
            if "first_required" in want["plan"]:
                got = {c["name"] for c in plan["semesters"][0]["courses"] if c["category"] == "전공필수"}
                assert got == set(want["plan"]["first_required"])
            continue
        r = service.check_graduation(p["year"], p["taken"] + want.get("add", []), p["dept"],
                                     p["extra_credits"], p["cert"])
        checks = {c["label"]: c for g in r["groups"] for c in g["checks"]}
        if "all_ok" in want:
            assert r["all_ok"] is want["all_ok"]
        elif want.get("absent"):
            assert not any(want["label"] in k or k.startswith("학과영역") for k in checks) \
                if want["label"] == "학과지정요건" else not any(k.startswith(want["label"]) for k in checks)
        else:
            c = checks[want["label"]]
            assert (c["earned"], c["required"]) == (want["earned"], want["required"])
            if "fill" in want:
                assert [re.sub(r"\(.*", "", flat(x)) for x in c["can_fill_with"]] == want["fill"]
            if "missing" in want:
                assert [m.split(" ", 1)[1] for m in c["missing"]] == want["missing"]


def test_sheet_round_trip(tmp_path):
    for f in ("cases.json", "profiles.json"):
        shutil.copy(ROOT / "eval" / f, tmp_path)
    fresh = json.loads((tmp_path / "cases.json").read_text(encoding="utf-8"))
    for c in fresh:
        c["review"] = {"result": "", "comment": ""}
    (tmp_path / "cases.json").write_text(json.dumps(fresh, ensure_ascii=False), encoding="utf-8")
    path = sheet.export(tmp_path)
    assert set(sheet.read_sheet(path)) == {c["id"] for c in CASES}
    text = path.read_text(encoding="utf-8-sig").splitlines(keepends=True)
    path.write_text("".join(text[:1]) + 'R01,,,,,,,o,\nR02,,,,,,,X,"최고 A, 확인"\n', encoding="cp949")  # 엑셀 저장 흉내
    with pytest.raises(SystemExit):  # 반영하지 않은 확인 내용은 덮어쓰지 않는다
        sheet.export(tmp_path)
    got = {c["id"]: c["review"] for c in sheet.import_(tmp_path)}
    assert got["R01"]["result"] == "O"
    assert got["R02"] == {"result": "X", "comment": "최고 A, 확인"}
    assert got["R03"]["result"] == ""
    sheet.export(tmp_path)


HOLDOUTS = [json.loads((ROOT / "eval" / f).read_text(encoding="utf-8")) for f in ("holdout.json", "holdout2.json")]


@pytest.mark.parametrize("case, profiles", [pytest.param(c, h["profiles"], id=c["id"]) for h in HOLDOUTS for c in h["cases"]])
def test_holdout_answers_match_rules_and_code(case, profiles):
    """새 문항의 정답이 근거 원문·판정 결과와 맞고, 정답 문장은 자기 채점 기준을 통과한다."""
    p = profiles.get(case.get("profile", ""))
    for e in case["evidence"]:
        a = rules.get(e["id"])
        assert a.applies_to(p["year"] if p else case["year"]) and flat(e["quote"]) in flat(a.text)
    for want in case.get("checks", []):
        r = service.check_graduation(p["year"], p["taken"] + (want.get("add") or []), p["dept"], p["extra_credits"], p["cert"])
        assert not r["unknown_courses"]
        c = next(c for g in r["groups"] for c in g["checks"] if c["label"] == want["label"])
        assert (c["earned"], c["required"]) == (want["earned"], want["required"])
    if want := case.get("plan"):
        plan = service.recommend_plan(p["year"], p["taken"], p["dept"], p["next"], max_credits=want["max"], extra_credits=p["extra_credits"])
        assert plan["elective_credits_still_needed"] == want["needed"]
    text = flat(case["answer"])
    assert all(re.search(x, text) for x in case["all"]) and not any(re.search(x, text) for x in case["none"])


@pytest.mark.parametrize("case", [c for c in CASES if "다음 학기" in c["question"] and any("add" in w for w in c.get("checks", []))], ids=by_id)
def test_next_semester_answers_use_open_courses(case):
    """'다음 학기에 들으면' 문항의 정답은 그 학기에 열리는 과목으로만 계산한다(나중 학기 값은 later로 표시)."""
    p = PROFILES[case["profile"]]
    cat = load_catalog(p["year"], p["dept"])
    for want in case["checks"]:
        if not want.get("later"):
            assert all(any(offered(c, int(p["next"][-1])) for c in cat.majors + cat.generals if c.name == n) for n in want.get("add", []))

"""명령줄 도구: 하위 명령마다 글 출력과 --json, 오류 처리를 확인한다."""

import json

from sugang import cli


def run(capsys, *argv):
    code = cli.main(list(argv))
    out = capsys.readouterr()
    return code, out.out, out.err


def test_depts_and_req(capsys):
    code, out, _ = run(capsys, "depts", "--year", "2026")
    assert code == 0 and "컴퓨터공학전공" in out
    code, out, _ = run(capsys, "req", "2026", "-d", "전기공학과")
    assert code == 0 and "area3.0" in out and "e-Advisor" in out


def test_check_text_and_json(capsys, tmp_path):
    f = tmp_path / "taken.txt"
    f.write_text("# 내 이수\n이산수학\n없는과목\n", encoding="utf-8")
    code, out, _ = run(capsys, "check", "2024", "-f", str(f), "--cert", "social_service")
    assert code == 0 and "못 찾은 과목: 없는과목" in out
    code, out, _ = run(capsys, "check", "2024", "--json", "-t", "이산수학")
    r = json.loads(out)
    assert r["matched_courses"] == 1 and r["all_ok"] is False


def test_taken_file_json_object(capsys, tmp_path):
    f = tmp_path / "state.json"
    f.write_text(json.dumps({"taken": ["이산수학"], "cert": {"social_service": True}}), encoding="utf-8")
    code, out, _ = run(capsys, "check", "2024", "--json", "-f", str(f))
    social = [c for g in json.loads(out)["groups"] for c in g["checks"] if "사회봉사" in c["label"]]
    assert code == 0 and social[0]["ok"]


def test_plan_and_search(capsys):
    code, out, _ = run(capsys, "plan", "2024", "-s", "4-1")
    assert code == 0 and "[4학년 1학기]" in out
    code, out, _ = run(capsys, "search", "2024", "자료구조", "-c", "전공선택")
    assert code == 0 and "1과목" in out


def test_bad_year_exits_2(capsys):
    code, _, err = run(capsys, "check", "2015")
    assert code == 2 and "2015학번" in err

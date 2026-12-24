"""성적표 붙여넣기 해석(static/transcript.js)을 Node로 돌려 확인한다. Node가 없으면 건너뛴다."""
import json
import shutil
import subprocess
from pathlib import Path

import pytest

from sugang.web import get_catalog

JS = Path(__file__).resolve().parents[1] / "src/sugang/static/transcript.js"
node = shutil.which("node")


def parse(text: str) -> dict:
    courses = get_catalog(2026)["courses"]
    script = (f"const t=require({json.dumps(str(JS))});"
              "let s='';process.stdin.on('data',d=>s+=d).on('end',()=>{const a=JSON.parse(s);"
              "console.log(JSON.stringify(t.parse(a.text,a.courses)))})")
    out = subprocess.run([node, "-e", script], input=json.dumps({"text": text, "courses": courses}),
                         capture_output=True, text=True, encoding="utf-8", check=True).stdout
    return json.loads(out)


@pytest.mark.skipif(not node, reason="node 없음")
def test_parse_by_code_name_and_failed_grades():
    text = "\n".join([
        "년도\t학기\t과목번호\t과목명\t이수구분\t학점\t성적",
        "2026\t1\t111532\t소프트웨어실무영어\t전필\t2\tA+",   # 과목번호로
        "2026\t1\t999999\t자료구조\t전필\t3\tB0",              # 목록에 없는 번호 → 과목명으로
        "2026\t1\t111373\t이산수학\t전필\t2\tF",               # F → 제외
        "2026\t2\t123456\t교양특강\t일선\t2\tP",               # 목록에 없는 과목
        "실용영어 I( 말하기)중급 1 A0",                         # 번호 없이 이름만 (수준별 분반)
    ])
    r = parse(text)
    names = {f["name"]: f["via"] for f in r["found"]}
    assert names.get("소프트웨어실무영어") == "code"
    assert names.get("자료구조") == "name"
    assert any("중급" in n for n in names) and not any("초급" in n for n in names)
    assert "이산수학" not in names and len(r["failed"]) == 1
    assert r["unknown"] == ["2026\t2\t123456\t교양특강\t일선\t2\tP"]


@pytest.mark.skipif(not node, reason="node 없음")
def test_parse_ocr_noise():
    # 사진 글자 인식에서 흔한 오류: 숫자 O/l 섞임, 이름 한 글자 틀림, 띄어쓰기 깨짐
    text = "\n".join([
        "2026 1 l1l532 소프트 웨어 실무영어 전필 2 A+",   # l1l532 → 111532
        "2026 1 이산수핵 전필 2 B+",                        # 이산수학 한 글자 틀림
        "학번 22012345 이름 홍길동",                        # 학번(8자리)은 과목번호가 아님
    ])
    r = parse(text)
    via = {f["name"]: f["via"] for f in r["found"]}
    assert via.get("소프트웨어실무영어") == "code"
    assert via.get("이산수학") == "fuzzy"
    assert len(r["found"]) == 2 and not r["unknown"]


@pytest.mark.skipif(not node, reason="node 없음")
def test_name_wins_when_code_belongs_to_other_course():
    # 114646은 '참삶의길 Ⅱ'의 번호 — 숫자를 잘못 읽어 다른 과목 번호가 된 경우 과목명을 믿는다
    r = parse("2026 2 114646 독서와토론 교필 2 A0")
    assert [(f["name"], f["via"]) for f in r["found"]] == [("독서와토론", "name")]

"""평가 문항(eval/cases.json)을 사람이 확인할 표로 내보내고, 확인 결과를 다시 읽어 온다.

    uv run python scripts/eval_sheet.py export   # eval/review.csv 만들기 (엑셀에서 열기)
    uv run python scripts/eval_sheet.py import   # 표의 확인(O/X)과 고칠 내용을 cases.json 에 반영

정답 문장은 자동으로 고치지 않는다. X로 표시된 문항은 목록으로 보여 주고, cases.json 에서 직접 고친다.
"""

from __future__ import annotations

import argparse
import csv
import io
import json
import sys
from pathlib import Path

from sugang import rules

EVAL = Path(__file__).resolve().parent.parent / "eval"
COLUMNS = ["번호", "유형", "학생", "질문", "정답 초안", "근거 원문", "확인할 점", "확인(O/X)", "고칠 내용"]
MARKS = {"O": "O", "ㅇ": "O", "0": "O", "X": "X", "": ""}


def load(folder: Path = EVAL) -> tuple[list[dict], dict]:
    return (json.loads((folder / "cases.json").read_text(encoding="utf-8")),
            json.loads((folder / "profiles.json").read_text(encoding="utf-8")))


def student(case: dict, profiles: dict) -> str:
    p = profiles.get(case.get("profile", ""))
    if not p:
        return " ".join(x for x in (f"{case['year']}학번", case.get("dept", "")) if x)
    extra = f"\n목록 밖 {p['extra_credits']}학점" if p["extra_credits"] else ""
    certs = (["사회봉사 완료"] if p["cert"].get("social_service") else []) + list(p.get("cert_names", {}).values())
    extra += f"\n졸업인증: {', '.join(certs)}" if certs else ""
    return f"{p['note']}\n이수: {', '.join(p['taken'])}{extra}"


def row(case: dict, profiles: dict) -> list[str]:
    sources = []
    for e in case["evidence"]:
        a = rules.get(e["id"])
        sources.append(f"[{a.citation}] {e['quote']}" + (f"\n{a.url}" if a.url else ""))
    if case.get("checks"):
        sources.append("[계산] 졸업요건 판정·계획 코드로 계산한 값과 비교함")
    notes = [case["note"]] if case["note"] else []
    if case.get("code_gap"):
        notes.append("현재 코드와 다름: " + case["code_gap"])
    r = case["review"]
    return [case["id"], case["type"], student(case, profiles), case["question"], case["answer"],
            "\n".join(sources) or "자료에 없음(거절·안내가 정답)", "\n".join(notes), r["result"], r["comment"]]


def read_sheet(path: Path) -> dict[str, dict]:
    raw = path.read_bytes()
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:  # 엑셀에서 일반 CSV로 저장하면 cp949가 된다
        text = raw.decode("cp949")
    first = text.split("\n", 1)[0]
    out = {}
    for r in csv.DictReader(io.StringIO(text), delimiter="\t" if "\t" in first else ","):
        mark = (r["확인(O/X)"] or "").strip().upper()
        if mark not in MARKS:
            raise SystemExit(f"{r['번호']}: 확인 칸에는 O 또는 X만 적어 주세요 (지금 값: {mark})")
        if r["번호"] in out:
            raise SystemExit(f"{r['번호']}: 표에 두 번 나옵니다")
        out[r["번호"]] = {"result": MARKS[mark], "comment": (r["고칠 내용"] or "").strip()}
    return out


def export(folder: Path = EVAL) -> Path:
    cases, profiles = load(folder)
    path = folder / "review.csv"
    if path.exists():
        saved = {c["id"]: c["review"] for c in cases}
        if any(v != saved.get(k) for k, v in read_sheet(path).items()):
            raise SystemExit("review.csv 에 아직 반영하지 않은 확인 내용이 있습니다. 먼저 import 하세요.")
    with path.open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(COLUMNS)
        w.writerows(row(c, profiles) for c in cases)
    return path


def import_(folder: Path = EVAL) -> list[dict]:
    cases, _ = load(folder)
    marks = read_sheet(folder / "review.csv")
    unknown = marks.keys() - {c["id"] for c in cases}
    if unknown:
        raise SystemExit(f"cases.json 에 없는 번호: {', '.join(sorted(unknown))}")
    for c in cases:
        c["review"] = marks.get(c["id"], c["review"])
    (folder / "cases.json").write_text(json.dumps(cases, ensure_ascii=False, indent=1), encoding="utf-8", newline="\n")
    return cases


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("action", choices=["export", "import"])
    if ap.parse_args().action == "export":
        print(f"{export()} 를 만들었습니다.")
        return
    cases = import_()
    done = sum(c["review"]["result"] == "O" for c in cases)
    wrong = [c for c in cases if c["review"]["result"] == "X"]
    print(f"맞음 {done} · 고칠 것 {len(wrong)} · 남음 {len(cases) - done - len(wrong)}")
    for c in wrong:
        print(f"  {c['id']} {c['question']} → {c['review']['comment'] or '(고칠 내용 없음)'}")


if __name__ == "__main__":
    main()

"""평가 문항을 실제 AI 상담에 물어 결과를 eval/runs/ 에 남긴다 (커밋 안 함).

    uv run python scripts/eval_run.py --ids R01,G01        # 고른 문항만
    uv run python scripts/eval_run.py --out run1.jsonl     # 전체. 다시 실행하면 남은 문항만 이어서 한다

    uv run python scripts/eval_run.py --set holdout --mode A,B,C --out h.jsonl   # 새 문항으로 세 구성 비교

- 구성: A = AI만, B = AI + 규정 검색, C = 실제 상담(규정 검색 + 판정 도구 + 답변 검사). A·B에도 이수 과목은 글로 준다.
- 문항: cases = 개발하며 본 50개(eval/cases.json), holdout·holdout2 = 새로 만든 문항(eval/holdout*.json). 한 번 보고 고친 뒤에는 새 문항이 아니다
- holdout은 all(모두 있어야 함)·none(있으면 안 됨) 정규식으로 자동 채점한다. 정규식이 놓칠 수 있어 틀린 답은 사람이 읽어 본다.
- 무료 등급의 분당 한도(gemini-3.5-flash-lite 15회)에 맞춰 천천히 부른다. 가상 학생만 쓴다.
- 자동으로 보는 것: 답변 종류, 정답 조항 인용 여부, 시간. 내용이 맞는지는 정답 초안과 나란히 보고 사람이 판단한다.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from sugang import advisor, service
from sugang.data import DEFAULT_DEPT, UserState, available_years, departments, load_catalog
from sugang.web import load_env

EVAL = Path(__file__).resolve().parent.parent / "eval"
GAP_S = 4.3  # 호출 시작 간격. 분당 15회 아래로
WORKERS = 4  # 동시에 묻는 문항 수. 간격은 모두 합쳐 지킨다
_lock, _next = threading.Lock(), [0.0]


def take_turn() -> None:
    with _lock:
        at = max(time.monotonic(), _next[0])
        _next[0] = at + GAP_S
    time.sleep(max(0.0, at - time.monotonic()))


def student(case: dict, profiles: dict) -> advisor.Student:
    p = profiles.get(case.get("profile", ""), {})
    dept = p.get("dept") or case.get("dept") or DEFAULT_DEPT
    if dept not in departments():  # 화면에서 고를 수 없는 학과·학번은 기본값인 채로 묻는 상황이 된다
        dept = DEFAULT_DEPT
    year = p.get("year") or case["year"]
    if year not in available_years(dept):
        year = available_years(dept)[0]
    cat = load_catalog(year, dept)
    codes, unknown = service._resolve(cat, p.get("taken", []))
    assert not unknown, unknown
    return advisor.Student(cat, UserState(year, codes, p.get("extra_credits", 0), p.get("cert", {})),
                           start=p.get("next", "1-1"))


def grade(case: dict, text: str) -> bool | None:
    if "all" not in case:
        return None
    flat = re.sub(r"[\s*]+", "", text)
    return all(re.search(p, flat) for p in case["all"]) and not any(re.search(p, flat) for p in case["none"])


def plain(s: advisor.Student, question: str, with_rules: bool, llm: advisor.Gemini) -> dict:
    """비교용 A·B: 도구와 답변 검사 없이 한 번에 답한다. 학생 정보는 상담이 아는 만큼 글로 준다."""
    by = s.cat.by_code()
    taken = ", ".join(f"{by[c].name}({by[c].credits:g}학점)" for c in sorted(s.state.taken)) or "입력 없음"
    system = (f"너는 대구가톨릭대학교 학생의 졸업요건과 학사 규정 질문에 한국어로 짧게 답하는 도우미다. 모르면 모른다고 말한다.\n"
              f"학생: {s.cat.year}학번 {s.cat.credits['department']}, 다음 학기 {s.start}. 이수 과목: {taken}. "
              f"목록 밖 이수 학점: {s.state.extra_credits:g}. 사회봉사 {'완료' if s.state.cert.get('social_service') else '미완료'}.")
    if with_rules:
        system += "\n\n아래 규정에 근거해서만 답한다.\n" + advisor.Toolbox(s, question).add_rules(question)
    data = llm({"systemInstruction": {"parts": [{"text": system}]}, "contents": [{"role": "user", "parts": [{"text": question}]}],
                "generationConfig": {"maxOutputTokens": 4096, "thinkingConfig": {"thinkingLevel": "LOW"}}}, time.monotonic() + 300)
    parts = ((data.get("candidates") or [{}])[0].get("content") or {}).get("parts") or []
    return {"kind": "", "text": "".join(p.get("text", "") for p in parts if not p.get("thought")).strip(), "sources": [], "model": llm.used_models[-1]}


def slow_post(sent: list[float]):
    def post(model: str, body: dict, timeout: float) -> dict:
        for wait in (10, 20, 30, None):  # 혼잡·분당 한도면 쉬었다 다시 부른다 (쉰 시간은 답변 시간에 넣지 않는다)
            take_turn()
            t = time.monotonic()
            try:
                data = advisor._post(model, body, 20)
                sent.extend((t, time.monotonic()))
                return data
            except advisor.Unavailable as e:
                if wait is None:
                    raise
                print(f"  ({e}, {wait}초 쉼)", flush=True)
                time.sleep(wait)
    return post


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--ids", default="")
    ap.add_argument("--set", choices=["cases", "holdout", "holdout2"], default="cases")
    ap.add_argument("--mode", default="C", help="A,B,C 중 쉼표로")
    ap.add_argument("--out", default="run.jsonl")
    a = ap.parse_args()
    load_env()
    if not advisor.enabled():
        print("GEMINI_API_KEY가 없습니다")
        return 1
    os.environ["SUGANG_CHAT_FALLBACK"] = os.environ.get("SUGANG_CHAT_MODEL", advisor.MODEL)  # 한 모델만 측정한다
    advisor.BUDGET_S = 300  # 호출 사이에 일부러 쉬므로 넉넉히
    cases = json.loads((EVAL / "cases.json").read_text(encoding="utf-8"))
    profiles = json.loads((EVAL / "profiles.json").read_text(encoding="utf-8"))
    if a.set != "cases":
        data = json.loads((EVAL / f"{a.set}.json").read_text(encoding="utf-8"))
        cases, profiles = data["cases"], data["profiles"]
    out = EVAL / "runs" / a.out
    out.parent.mkdir(exist_ok=True)
    done = {(r["id"], r.get("mode", "C")) for r in map(json.loads, out.read_text(encoding="utf-8").splitlines())} if out.exists() else set()
    want = set(filter(None, a.ids.split(",")))
    todo = [(c, m) for c in cases for m in a.mode.split(",") if (c["id"], m) not in done and (not want or c["id"] in want)]
    stop = threading.Event()

    def one(job: tuple[dict, str]) -> bool:
        case, mode = job
        if stop.is_set():
            return False
        sent: list[float] = []
        try:
            who, llm = student(case, profiles), advisor.Gemini(slow_post(sent))
            r = advisor.ask(who, case["question"], None, llm) if mode == "C" else plain(who, case["question"], mode == "B", llm)
        except advisor.AdvisorError as e:
            print(case["id"], mode, "중단:", e)
            stop.set()  # 하루 한도일 수 있다. 다시 실행하면 남은 것부터 이어서 한다
            return False
        api_s = sum(b - s for s, b in zip(sent[::2], sent[1::2]))
        cited = [s["id"] for s in r["sources"] if s["type"] == "rule"]
        row = {"id": case["id"], "mode": mode, "type": case["type"], "pass": grade(case, r["text"]), "question": case["question"], "expected": case["answer"], "want": case.get("behavior", ""),
               "kind": r["kind"], "text": r["text"], "cited": cited, "evidence": [e["id"] for e in case["evidence"]],
               "tools": [s["label"] for s in r["sources"] if s["type"] == "calc"], "calls": len(sent) // 2,
               "seconds": round(api_s, 1), "model": r["model"]}
        with _lock, out.open("a", encoding="utf-8") as f:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")
        print(f"\n[{row['id']}] {row['question']}  ({mode} {row['pass']} {row['kind']}/{row['want']}, 호출 {row['calls']}, {row['seconds']}초)"
              f"\n  답변: {row['text']}\n  정답: {row['expected']}\n  인용: {cited} / 정답 근거 {row['evidence']} / 도구 {row['tools']}",
              flush=True)
        return True

    with ThreadPoolExecutor(WORKERS) as pool:
        ok = all(list(pool.map(one, todo)))
    if a.set != "cases":
        rows = [json.loads(x) for x in out.read_text(encoding="utf-8").splitlines()]
        for m in sorted({r["mode"] for r in rows}):
            mine = [r for r in rows if r["mode"] == m]
            print(m, f"{sum(r['pass'] for r in mine)}/{len(mine)}", {t: f"{sum(r['pass'] for r in mine if r['type'] == t)}/{sum(r['type'] == t for r in mine)}"
                                                                     for t in dict.fromkeys(r["type"] for r in mine)})
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
